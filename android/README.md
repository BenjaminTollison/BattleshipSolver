# Battleship Solver for Android

A small Android shell around the desktop tool. At build time Gradle copies the solver
modules and `dashboard.html` from the repository root into the app, so there is only one
copy to maintain. If `server.py` gains a new import, add that file to `syncSolverPython` in
`app/build.gradle.kts`.

* `MainActivity.java` shows `dashboard.html` in a WebView.
* The page calls `window.AndroidSolver` instead of the web server.
* `bridge.py` mirrors the routes in `server.py`, run by the Python interpreter that
  [Chaquopy](https://chaquo.com/chaquopy/) bundles into the app.

Saved games live in the app's private storage. They aren't backed up, and uninstalling the
app deletes them.

## Build

You need JDK 17, Python 3.14 and the Android SDK (`platforms;android-36`,
`build-tools;36.0.0`), with `JAVA_HOME` and `ANDROID_HOME` set.

```bash
cd android
./gradlew assembleRelease      # app/build/outputs/apk/release/
adb install -r app/build/outputs/apk/release/app-release.apk
```

## Beta

`./gradlew assembleBeta` builds the pre-release, "Battleship Solver Beta"
(`app/build/outputs/apk/beta/app-beta.apk`). It has its own application id, ending in `.beta`,
so it installs beside the stable app and keeps its own games. It is signed with the same key.

Only the beta contains the [Blood engine](../blood/README.md). `assembleRelease` strips it from
the page, so the stable app calculates everything in Python. The beta's version is set under
`androidComponents` in `app/build.gradle.kts`.

## Signing

Release builds are signed when these properties are in `~/.gradle/gradle.properties`.
Without them the result is `app-release-unsigned.apk`, which Android won't install.

```
battleshipStoreFile=/path/to/key.jks
battleshipStorePassword=...
battleshipKeyAlias=...
battleshipKeyPassword=...
```

Never commit the key or its password, and keep a backup of both. Android only accepts an
update signed with the same key as the installed app.

## Release a new version

1. Raise `versionCode` (by 1) and `versionName` in `app/build.gradle.kts`.
2. Build, install on a phone and play a few moves.
3. Publish a GitHub release tagged `v<versionName>` with the APK attached. Mark a beta as a
   pre-release, so the stable version stays "Latest".
