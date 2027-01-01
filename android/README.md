# FitMe Android shell

One system WebView pointed at the FitMe server — the thin-client wrapper
over the **same** unified SPA the browser runs (`avatar-ui/`, served at
`/avatar/`; the server root `/` redirects there). Zero ML/3D compute on
the device: every mesh, frame and measurement is produced by the server.

- Server URL is baked in at build time from `gradle.properties`
  (`fitme.server`, default `http://192.168.1.100:8080/`).
- No third-party dependencies: a single system WebView is the whole app.

Build: open this directory in Android Studio (or
`cd android && ./gradlew assembleDebug` with the Android SDK configured)
and install `app/build/outputs/apk/debug/app-debug.apk`.

Roadmap: a PWA/Capacitor wrapper around the production `avatar-ui`
build replaces this shell — the frontend itself is never forked per
platform.
