package com.tomeygeneral.elgrande;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Runs the arm64 Ollama executable packaged in this APK on the phone itself. */
public class OllamaRuntimeService extends Service {
    private static final String TAG = "ElGrandeOllama";
    private static final String CHANNEL_ID = "el_grande_ollama";
    private static final int NOTIFICATION_ID = 8401;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private volatile Process process;

    @Override public void onCreate() {
        super.onCreate();
        createNotificationChannel();
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        startForeground(NOTIFICATION_ID, buildNotification());
        worker.execute(() -> startOllama(startId));
        return START_STICKY;
    }

    private void startOllama(int startId) {
        if (isProcessRunning()) return;
        File runtimeDir = new File(getFilesDir(), "ollama/runtime");
        writeRuntimeStatus(runtimeDir, "starting", "Preparing the bundled Ollama runtime.");
        try {
            if (isLocalOllamaAlreadyRunning()) {
                writeRuntimeStatus(runtimeDir, "ready", "A local Ollama API is already responding.");
                stopSelf(startId);
                return;
            }
            if (!"arm64-v8a".equals(Build.SUPPORTED_ABIS[0])) {
                throw new IOException("This bundled Ollama runtime requires a 64-bit ARM phone.");
            }
            File homeDir = new File(getFilesDir(), "ollama/home");
            File modelsDir = new File(getFilesDir(), "ollama/models");
            File tempDir = new File(getCacheDir(), "ollama/tmp");
            ensureDirectory(runtimeDir);
            ensureDirectory(homeDir);
            ensureDirectory(modelsDir);
            ensureDirectory(tempDir);

            String bundledVersion = readAssetText("ollama/version.txt").trim();
            File executable = new File(runtimeDir, "ollama");
            File versionFile = new File(runtimeDir, "version.txt");
            String installedVersion = versionFile.isFile() ? readFileText(versionFile).trim() : "";
            if (!executable.isFile() || !bundledVersion.equals(installedVersion)) {
                File staged = new File(runtimeDir, "ollama.new");
                copyAsset("ollama/ollama-arm64-v8a", staged);
                if (!staged.setExecutable(true, true)) {
                    staged.delete();
                    throw new IOException("Android could not mark the bundled Ollama runtime executable.");
                }
                if (executable.exists() && !executable.delete()) {
                    staged.delete();
                    throw new IOException("Could not replace the previous Ollama runtime.");
                }
                if (!staged.renameTo(executable)) {
                    staged.delete();
                    throw new IOException("Could not install the bundled Ollama runtime.");
                }
                writeText(versionFile, bundledVersion);
            } else if (!executable.canExecute() && !executable.setExecutable(true, true)) {
                throw new IOException("The installed Ollama runtime is not executable.");
            }

            ProcessBuilder builder = new ProcessBuilder(executable.getAbsolutePath(), "serve");
            builder.directory(runtimeDir);
            builder.environment().put("HOME", homeDir.getAbsolutePath());
            builder.environment().put("OLLAMA_MODELS", modelsDir.getAbsolutePath());
            builder.environment().put("OLLAMA_HOST", "127.0.0.1:11434");
            builder.environment().put("OLLAMA_NO_CLOUD", "1");
            builder.environment().put("TMPDIR", tempDir.getAbsolutePath());
            String nativeLibraries = getApplicationInfo().nativeLibraryDir;
            String oldLibraryPath = builder.environment().get("LD_LIBRARY_PATH");
            builder.environment().put("LD_LIBRARY_PATH", nativeLibraries
                    + (oldLibraryPath == null || oldLibraryPath.isEmpty() ? "" : ":" + oldLibraryPath));

            Process started = builder.start();
            started.getOutputStream().close();
            process = started;
            writeRuntimeStatus(runtimeDir, "starting", "Ollama process started; waiting for its local API.");
            drainOutput(started);
            monitorExit(started, startId);
        } catch (Exception error) {
            Log.e(TAG, "Bundled Ollama failed to start", error);
            writeRuntimeStatus(runtimeDir, "failed", error.getClass().getSimpleName() + ": " + error.getMessage());
            stopSelf(startId);
        }
    }

    private void drainOutput(Process child) {
        Thread drainer = new Thread(() -> {
            byte[] buffer = new byte[8192];
            try (InputStream stream = child.getInputStream()) {
                while (stream.read(buffer) != -1) { /* Keep the server's output pipe drained. */ }
            } catch (IOException ignored) { }
        }, "ollama-output-drain");
        drainer.setDaemon(true);
        drainer.start();
    }

    private void monitorExit(Process child, int startId) {
        Thread monitor = new Thread(() -> {
            try {
                int code = child.waitFor();
                Log.e(TAG, "Bundled Ollama exited with code " + code);
                writeRuntimeStatus(new File(getFilesDir(), "ollama/runtime"), "failed",
                        "Ollama exited with code " + code + ".");
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            } finally {
                if (process == child) {
                    process = null;
                    stopSelf(startId);
                }
            }
        }, "ollama-process-monitor");
        monitor.setDaemon(true);
        monitor.start();
    }

    private boolean isProcessRunning() {
        Process current = process;
        if (current == null) return false;
        try {
            current.exitValue();
            process = null;
            return false;
        } catch (IllegalThreadStateException stillRunning) {
            return true;
        }
    }

    private boolean isLocalOllamaAlreadyRunning() {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress("127.0.0.1", 11434), 300);
            return true;
        } catch (IOException unavailable) {
            return false;
        }
    }

    private String readAssetText(String name) throws IOException {
        try (InputStream input = getAssets().open(name)) {
            return new String(readAll(input), java.nio.charset.StandardCharsets.UTF_8);
        }
    }

    private String readFileText(File file) throws IOException {
        try (InputStream input = new java.io.FileInputStream(file)) {
            return new String(readAll(input), java.nio.charset.StandardCharsets.UTF_8);
        }
    }

    private byte[] readAll(InputStream input) throws IOException {
        java.io.ByteArrayOutputStream output = new java.io.ByteArrayOutputStream();
        byte[] buffer = new byte[256];
        int count;
        while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
        return output.toByteArray();
    }

    private void copyAsset(String asset, File destination) throws IOException {
        try (InputStream input = getAssets().open(asset);
             FileOutputStream output = new FileOutputStream(destination, false)) {
            byte[] buffer = new byte[1024 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
    }

    private void writeText(File destination, String value) throws IOException {
        try (FileOutputStream output = new FileOutputStream(destination, false)) {
            output.write(value.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.getFD().sync();
        }
    }

    private void writeRuntimeStatus(File directory, String state, String message) {
        try {
            ensureDirectory(directory);
            File temporary = new File(directory, "status.txt.new");
            File target = new File(directory, "status.txt");
            String cleanMessage = message == null ? "" : message.replace('\n', ' ').replace('\r', ' ');
            writeText(temporary, state + "\n" + cleanMessage + "\n");
            if (target.exists() && !target.delete()) throw new IOException("Cannot replace Ollama status file.");
            if (!temporary.renameTo(target)) throw new IOException("Cannot save Ollama status file.");
        } catch (Exception error) {
            Log.w(TAG, "Could not save Ollama runtime status", error);
        }
    }

    private void ensureDirectory(File directory) throws IOException {
        if (!directory.isDirectory() && !directory.mkdirs()) {
            throw new IOException("Could not create app storage for Ollama.");
        }
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, "El Grande local AI", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("Shows when El Grande's local Ollama service is running.");
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) manager.createNotificationChannel(channel);
        }
    }

    private Notification buildNotification() {
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return builder.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("El Grande local AI")
                .setContentText("Bundled Ollama service is running on this phone")
                .setOngoing(true)
                .build();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onDestroy() {
        worker.shutdownNow();
        Process current = process;
        process = null;
        if (current != null) {
            current.destroy();
            writeRuntimeStatus(new File(getFilesDir(), "ollama/runtime"), "stopped",
                    "The bundled Ollama service stopped.");
        }
        super.onDestroy();
    }
}
