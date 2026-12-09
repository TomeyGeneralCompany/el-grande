package com.tomeygeneral.elgrande;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.util.Log;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Runs the arm64 Ollama executable packaged in nativeLibraryDir (libollama.so). */
public class OllamaRuntimeService extends Service {
    private static final String TAG = "ElGrandeOllama";
    private static final String CHANNEL_ID = "el_grande_ollama";
    private static final int NOTIFICATION_ID = 8401;
    private static final int MAX_LOG_LINES = 12;

    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Deque<String> recentOutput = new ArrayDeque<>();
    private volatile Process process;
    private volatile Thread outputDrainer;

    @Override
    public void onCreate() {
        super.onCreate();
        createNotificationChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForegroundCompat();
        if (!isProcessRunning()) {
            writeRuntimeStatus(
                    new File(getFilesDir(), "ollama/runtime"),
                    "starting",
                    "Starting El Grande's bundled Ollama runtime..."
            );
        }
        worker.execute(() -> startOllama(startId));
        return START_STICKY;
    }

    private void startForegroundCompat() {
        Notification notification = buildNotification();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }

    private void startOllama(int startId) {
        File statusDir = new File(getFilesDir(), "ollama/runtime");
        if (isProcessRunning()) {
            if (isOllamaApiHealthy()) {
                writeRuntimeStatus(statusDir, "ready", "Bundled Ollama is running on 127.0.0.1:11434.");
            }
            return;
        }
        writeRuntimeStatus(statusDir, "starting", "Preparing the bundled Ollama runtime.");
        try {
            if (isOllamaApiHealthy()) {
                writeRuntimeStatus(statusDir, "ready", "A local Ollama API is already responding.");
                stopSelf(startId);
                return;
            }
            if (Build.SUPPORTED_ABIS == null || Build.SUPPORTED_ABIS.length == 0
                    || !hasArm64Support(Build.SUPPORTED_ABIS)) {
                throw new IOException("This bundled Ollama runtime requires a 64-bit ARM phone.");
            }

            File homeDir = getFilesDir();
            migrateLegacyModels();
            cleanupLegacyAssetBinary();

            File modelsDir = new File(homeDir, ".ollama/models");
            File tmpDir = new File(getCacheDir(), "ollama-tmp");
            ensureDirectory(modelsDir);
            ensureDirectory(tmpDir);

            String nativeLibraries = getApplicationInfo().nativeLibraryDir;
            if (nativeLibraries == null || nativeLibraries.isEmpty()) {
                throw new IOException("Android nativeLibraryDir is unavailable.");
            }
            File executable = new File(nativeLibraries, "libollama.so");
            File cppRuntime = new File(nativeLibraries, "libc++_shared.so");
            if (!executable.isFile()) {
                throw new IOException("Bundled Ollama executable not found at " + executable.getAbsolutePath());
            }
            if (!cppRuntime.isFile()) {
                throw new IOException("Bundled C++ runtime not found at " + cppRuntime.getAbsolutePath());
            }
            if (!executable.canExecute()) {
                executable.setExecutable(true, false);
            }
            if (!executable.canExecute()) {
                throw new IOException("Bundled Ollama executable is not marked executable.");
            }

            ProcessBuilder builder = new ProcessBuilder(executable.getAbsolutePath(), "serve");
            builder.directory(homeDir);
            Map<String, String> env = builder.environment();
            env.put("HOME", homeDir.getAbsolutePath());
            env.put("TMPDIR", tmpDir.getAbsolutePath());
            env.put("OLLAMA_MODELS", modelsDir.getAbsolutePath());
            env.put("OLLAMA_HOST", "127.0.0.1:11434");
            env.put("OLLAMA_MAX_LOADED_MODELS", "1");
            env.put("OLLAMA_NUM_PARALLEL", "1");
            env.put("OLLAMA_KEEP_ALIVE", "10m");
            env.put("OLLAMA_FLASH_ATTENTION", "0");
            env.put("OLLAMA_DEBUG", "1");

            String oldLibraryPath = env.get("LD_LIBRARY_PATH");
            env.put("LD_LIBRARY_PATH", nativeLibraries
                    + (oldLibraryPath == null || oldLibraryPath.isEmpty() ? "" : ":" + oldLibraryPath));

            String certDirs = resolveCaCertDirs();
            if (!certDirs.isEmpty()) {
                env.put("SSL_CERT_DIR", certDirs);
            }

            builder.redirectErrorStream(true);

            synchronized (recentOutput) {
                recentOutput.clear();
            }
            Process started = builder.start();
            started.getOutputStream().close();
            process = started;
            writeRuntimeStatus(statusDir, "starting", "Ollama process started; waiting for its local API.");
            drainOutput(started);
            monitorReady(started, statusDir);
            monitorExit(started, startId, statusDir);
        } catch (Exception error) {
            Log.e(TAG, "Bundled Ollama failed to start", error);
            writeRuntimeStatus(statusDir, "failed", error.getClass().getSimpleName() + ": " + error.getMessage());
            stopSelf(startId);
        }
    }

    private static boolean hasArm64Support(String[] abis) {
        for (String abi : abis) {
            if ("arm64-v8a".equals(abi)) return true;
        }
        return false;
    }

    private static String resolveCaCertDirs() {
        List<String> dirs = new ArrayList<>();
        String[] candidates = {
                "/apex/com.android.conscrypt/cacerts",
                "/system/etc/security/cacerts"
        };
        for (String path : candidates) {
            File dir = new File(path);
            String[] files = dir.isDirectory() ? dir.list() : null;
            if (files != null && files.length > 0) {
                dirs.add(path);
            }
        }
        return String.join(":", dirs);
    }

    private void cleanupLegacyAssetBinary() {
        try {
            File legacy = new File(getFilesDir(), "bin/arm64-v8a/ollama");
            if (legacy.isFile()) {
                legacy.delete();
            }
        } catch (Exception ignored) {
        }
    }

    private void drainOutput(Process child) {
        Thread drainer = new Thread(() -> {
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                    child.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    String trimmed = line.trim();
                    if (!trimmed.isEmpty()) {
                        String capped = trimmed.length() > 400 ? trimmed.substring(trimmed.length() - 400) : trimmed;
                        synchronized (recentOutput) {
                            while (recentOutput.size() >= MAX_LOG_LINES) {
                                recentOutput.removeFirst();
                            }
                            recentOutput.addLast(capped);
                        }
                        Log.i(TAG, capped);
                    }
                }
            } catch (IOException ignored) {
            }
        }, "ollama-output-drain");
        drainer.setDaemon(true);
        outputDrainer = drainer;
        drainer.start();
    }

    private String recentOutputSummary() {
        synchronized (recentOutput) {
            if (recentOutput.isEmpty()) return "";
            String joined = String.join(" | ", recentOutput);
            return joined.length() > 1000 ? joined.substring(joined.length() - 1000) : joined;
        }
    }

    private void monitorReady(Process child, File statusDir) {
        Thread readiness = new Thread(() -> {
            long deadline = System.currentTimeMillis() + 45_000L;
            while (System.currentTimeMillis() < deadline && process == child && isProcessAlive(child)) {
                if (isOllamaApiHealthy()) {
                    writeRuntimeStatus(statusDir, "ready", "Bundled Ollama is running on 127.0.0.1:11434.");
                    return;
                }
                try {
                    Thread.sleep(400L);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    return;
                }
            }
        }, "ollama-ready-check");
        readiness.setDaemon(true);
        readiness.start();
    }

    private void monitorExit(Process child, int startId, File statusDir) {
        Thread monitor = new Thread(() -> {
            try {
                int code = child.waitFor();
                Thread drainer = outputDrainer;
                if (drainer != null) drainer.join(1500);
                Log.e(TAG, "Bundled Ollama exited with code " + code);
                String tail = recentOutputSummary();
                String detail = tail.isEmpty() ? "No output was produced." : "Last output: " + tail;
                writeRuntimeStatus(statusDir, "failed", "Ollama exited with code " + code + ". " + detail);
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

    private static boolean isProcessAlive(Process child) {
        if (child == null) return false;
        try {
            child.exitValue();
            return false;
        } catch (IllegalThreadStateException stillRunning) {
            return true;
        }
    }

    private boolean isProcessRunning() {
        Process current = process;
        if (!isProcessAlive(current)) {
            if (current != null) process = null;
            return false;
        }
        return true;
    }

    private boolean isOllamaApiHealthy() {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL("http://127.0.0.1:11434/api/tags").openConnection();
            conn.setConnectTimeout(500);
            conn.setReadTimeout(1000);
            return conn.getResponseCode() == 200;
        } catch (IOException unavailable) {
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private void migrateLegacyModels() {
        File oldModels = new File(getFilesDir(), "ollama/models");
        File newModels = new File(getFilesDir(), ".ollama/models");
        if (!oldModels.isDirectory() || newModels.exists()) return;
        File parent = newModels.getParentFile();
        if (parent != null && !parent.isDirectory()) parent.mkdirs();
        if (!oldModels.renameTo(newModels)) {
            Log.w(TAG, "Could not move the existing Ollama model directory; leaving it intact.");
        }
    }

    private void writeText(File destination, String value) throws IOException {
        try (FileOutputStream output = new FileOutputStream(destination, false)) {
            output.write(value.getBytes(StandardCharsets.UTF_8));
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
            throw new IOException("Could not create app storage for Ollama: " + directory.getAbsolutePath());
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

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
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
