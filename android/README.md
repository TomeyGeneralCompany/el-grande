# El Grande Android

This Android app runs the current El Grande shop desk, outreach/inbox service, and authenticated Qwen controller from the repository's current source in local Python servers and SQLite databases. The APK includes the current inbox, email drafts, campaigns, email send/receive flows, and the Qwen controller. It is not the older 0.14.0 gold dashboard branch.

The Android project uses Chaquopy and an embedded WebView for the existing app screens. The shop desk binds to phone loopback on port 8765, outreach/inbox binds to 5050, and the authenticated Qwen controller binds to 8766. Links between the local app screens stay in El Grande. Email actions use the configured Gmail SMTP/IMAP connection from the app's private settings. Local Qwen inference uses the Android Ollama Server companion on port 11434; Settings links to its installer and the `qwen3:4b` model page, and the readiness panel can recheck the running model. The Android build bundles `tzdata` so `America/Detroit` is available when the dashboard renders.

## Build

Run GitHub Actions **El Grande Android APK** on this branch, or use `gradle :app:assembleDebug` from this directory with Java 17, Android SDK 35, and Python 3.12 installed. The workflow publishes a debug APK artifact.

## Android scope

Shop desk routes and UI come from current main, including work orders, inventory, payments, cashbook, appointments, POS, and current dashboard styling. The outreach service and Qwen controller use private app storage; the sender email is refreshed from the same saved settings file at each draft. Install the linked Ollama Server companion and pull `qwen3:4b` there before using local Qwen drafting. Desktop-only systemd scheduling is not started by this Android app. Third-party email connections still need device configuration.

Each Android install has its own private database. Uninstalling the app removes those local records. Keep the same release signing key for in-place upgrades.
