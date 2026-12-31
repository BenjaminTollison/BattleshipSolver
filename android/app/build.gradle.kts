plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The solver and dashboard live once, at the repository root. Copy them in at
// build time so the desktop and Android versions can't drift apart.
val repoRoot = rootDir.parentFile
val solverPython = layout.buildDirectory.dir("generated/solver/python")
val stableAssets = layout.buildDirectory.dir("generated/solver/assets/stable")
val betaAssets = layout.buildDirectory.dir("generated/solver/assets/beta")

val syncSolverPython = tasks.register<Sync>("syncSolverPython") {
    from(repoRoot) {
        include("engine.py", "server.py", "strategies.py", "game_history.py", "opponent_learning.py")
    }
    into(solverPython)
}
// Only the beta carries the Blood engine. Everything else gets the page without it, which
// removes the engine setting and leaves every calculation to Python.
val syncStableAssets = tasks.register<Sync>("syncStableAssets") {
    from(repoRoot) { include("dashboard.html") }
    into(stableAssets)
    filteringCharset = "UTF-8"
    filter { line -> if (line.startsWith("const BLOOD_WASM = ")) "const BLOOD_WASM = \"\";" else line }
}
val syncBetaAssets = tasks.register<Sync>("syncBetaAssets") {
    from(repoRoot) { include("dashboard.html") }
    into(betaAssets)
}

// Release signing is read from ~/.gradle/gradle.properties (never from the repo).
// Without it, assembleRelease produces an unsigned APK.
val storePath = providers.gradleProperty("battleshipStoreFile").orNull

android {
    namespace = "io.github.benjamintollison.battleshipsolver"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.benjamintollison.battleshipsolver"
        minSdk = 24
        targetSdk = 36
        versionCode = 3
        versionName = "1.2.0"
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")   // phones, emulator
        }
    }

    signingConfigs {
        if (storePath != null) {
            create("release") {
                storeFile = file(storePath)
                storePassword = providers.gradleProperty("battleshipStorePassword").get()
                keyAlias = providers.gradleProperty("battleshipKeyAlias").get()
                keyPassword = providers.gradleProperty("battleshipKeyPassword").get()
            }
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("release")
        }
        // The pre-release: its own app, installed beside the stable one, signed with the same key.
        create("beta") {
            initWith(getByName("release"))
            applicationIdSuffix = ".beta"
        }
    }

    sourceSets.getByName("debug").assets.directories.add(stableAssets.get().asFile.path)
    sourceSets.getByName("release").assets.directories.add(stableAssets.get().asFile.path)
    sourceSets.getByName("beta").assets.directories.add(betaAssets.get().asFile.path)
}

androidComponents {
    onVariants(selector().withBuildType("beta")) { variant ->
        variant.outputs.forEach {
            it.versionCode.set(4)
            it.versionName.set("1.3.0-beta.1")
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.14"
    }
    sourceSets.getByName("main") {
        srcDir(solverPython.get().asFile)
    }
}

tasks.named("preBuild") { dependsOn(syncStableAssets, syncBetaAssets) }
tasks.matching { it.name.matches(Regex("merge.*PythonSources")) }.configureEach {
    dependsOn(syncSolverPython)
}
