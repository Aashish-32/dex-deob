# Evaluating on real Android apps

The pipeline runs on any real obfuscated `.apk`/`.jar`/`.dex`. The catch is **ground
truth**: the two headline metrics need to know the original names.

| Metric | Needs |
|---|---|
| Re-compilability | just the APK + `android.jar` on the `javac` classpath (`eval --classpath`) |
| Semantic similarity | the R8 **`mapping.txt`** for that build (original ↔ obfuscated) |

So similarity requires an app **we build ourselves with R8** (F-Droid binaries are
usually not obfuscated and never ship `mapping.txt`). Re-compilability alone can be
measured on any obfuscated APK.

## Path 1 — build an open-source app with R8 (full ground truth)

On a machine with Android Studio / the Gradle wrapper:

1. Clone a small open-source app that has a Gradle build.
2. In the app module's `build.gradle`, enable R8 for release:
   ```groovy
   android { buildTypes { release {
       minifyEnabled true
       proguardFiles getDefaultProguardFile('proguard-android-optimize.txt'), 'proguard-rules.pro'
   } } }
   ```
3. `./gradlew assembleRelease`
4. Collect the artifacts:
   - APK: `app/build/outputs/apk/release/app-release.apk` (or `-unsigned.apk`)
   - mapping: `app/build/outputs/mapping/release/mapping.txt`
5. Run the pipeline on your PC:
   ```bash
   python -m dex_deob run app-release.apk --out out/realapp --model llama3:8b
   python -m dex_deob eval --out out/realapp --mapping mapping.txt \
       --classpath "$ANDROID_HOME/platforms/android-34/android.jar"
   ```

Caveats on real APKs: many classes won't compile standalone (missing third-party
deps on the classpath) — that is expected; the metric counts over files that compiled
*before* renaming. Resources/manifest classes (`R`, `BuildConfig`) are noise; the
naming heuristic already skips non-obfuscated names.

## Path 2 — any obfuscated APK (re-compilability + qualitative only)

No `mapping.txt`, so no similarity — but you still get re-compilability and can eyeball
the recovered names:

```bash
python -m dex_deob run some-obfuscated.apk --out out/x --model llama3:8b
python -m dex_deob eval --out out/x --classpath ".../android.jar"   # recompilability only
```

## Path 3 — android-API-rich synthetic apps (reproducible stand-in, no Gradle)

If building real apps is impractical, richer synthetic apps that call real framework
APIs (so the SDK anchors are genuine) can be compiled against `android.jar` and
obfuscated with R8 via `tools/build_dataset.py` (needs `--classpath android.jar` support;
small enhancement). Still synthetic, but exercises the real anchor signal the thesis
relies on, and stays fully reproducible for the ablation.
