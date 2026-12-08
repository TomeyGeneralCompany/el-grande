# El Grande Android

This Android shell runs the current El Grande shop desk from the repository's main branch in a local Python server and SQLite database. The APK is built from the same `integrations/all_by_devoll/` source as the current desktop app; it is not the older 0.14.0 gold dashboard branch.

The Android project uses Chaquopy and an embedded WebView. The local dashboard binds only to phone loopback. The Android build bundles `tzdata` so `America/Detroit` is available when the dashboard renders.

## Build

Run GitHub Actions **El Grande Android APK** on this branch, or use `gradle :app:assembleDebug` from this directory with Java 17, Android SDK 35, and Python 3.12 installed. The workflow publishes a debug APK artifact.

## Android scope

Shop desk routes and UI come from current main, including work orders, inventory, payments, cashbook, appointments, POS, and current dashboard styling. The separate desktop outreach web app and the Ollama/Qwen controller are not started by this Android shell. Third-party connections still need device testing and configuration.

Each Android install has its own private database. Uninstalling the app removes those local records. Keep the same release signing key for in-place upgrades.
