# El Grande Android

This Android app runs the current El Grande shop desk and the outreach/inbox service from the repository's current source in local Python servers and SQLite databases. The APK includes the current inbox, email drafts, campaigns, and email send/receive flows; both local services stay inside the Android app. It is not the older 0.14.0 gold dashboard branch.

The Android project uses Chaquopy and an embedded WebView for the existing app screens. The shop desk binds to phone loopback on port 8765, and the outreach/inbox service binds to phone loopback on port 5050. Links between those two local app services remain in El Grande; they are not opened in an external browser. Email actions use the configured Gmail SMTP/IMAP connection from the app's private settings. The Android build bundles `tzdata` so `America/Detroit` is available when the dashboard renders.

## Build

Run GitHub Actions **El Grande Android APK** on this branch, or use `gradle :app:assembleDebug` from this directory with Java 17, Android SDK 35, and Python 3.12 installed. The workflow publishes a debug APK artifact.

## Android scope

Shop desk routes and UI come from current main, including work orders, inventory, payments, cashbook, appointments, POS, and current dashboard styling. The outreach service uses the app's private storage for its local database and shares the saved email configuration with the shop desk. Ollama/Qwen and desktop-only systemd scheduling are not started by this Android app. Third-party email connections still need device configuration.

Each Android install has its own private database. Uninstalling the app removes those local records. Keep the same release signing key for in-place upgrades.
