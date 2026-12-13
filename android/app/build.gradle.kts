plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The solver and dashboard live once, at the repository root. Copy them in at
// build time so the desktop and Android versions can't drift apart.
val repoRoot = rootDir.parentFile
val solverPython = layout.buildDirectory.dir("generated/solver/python")
val solverAssets = layout.buildDirectory.dir("generated/solver/assets")

val syncSolverPython = tasks.register<Sync>("syncSolverPython") {
    from(repoRoot) {
        include("engine.py", "server.py", "strategies.py", "game_history.py", "opponent_learning.py")
    }
    into(solverPython)
}
val syncSolverAssets = tasks.register<Sync>("syncSolverAssets") {
    from(repoRoot) { include("dashboard.html") }
    into(solverAssets)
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
        versionCode = 2
        versionName = "1.1.0"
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
    }

    sourceSets.getByName("main") {
        assets.directories.add(solverAssets.get().asFile.path)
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

tasks.named("preBuild") { dependsOn(syncSolverAssets) }
tasks.matching { it.name.matches(Regex("merge.*PythonSources")) }.configureEach {
    dependsOn(syncSolverPython)
}
