**Pre-release.** The latest stable version is still 1.2.0, which uses Python.

This beta calculates the heat map with a new engine written in Blood and compiled to WebAssembly. Blood is an
early pre-alpha language, so expect rough edges.

- **Settings → Engine** switches between Blood (the default in this beta) and Python
- Both engines follow the same rules, and their answers are tested against each other
- The experimental strategies, opponent learning and saved games still use Python
- If the Blood engine fails, the app uses Python for that calculation and says so under the heat map

**Install:** download the `.apk` below on your phone and open it. It installs as a separate app, "Battleship Solver
Beta", beside the stable one, and doesn't share its games or settings. Needs Android 7 or newer on a 64-bit phone.
