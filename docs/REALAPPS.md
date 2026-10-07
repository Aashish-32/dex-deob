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

## Path 1 — build an open-source app, then obfuscate ITS code with our R8 rules

> **Why not just use the app's own release build?** We tried (`android/architecture-samples`).
> A stock `assembleRelease` keeps every meaningful app class name — Hilt, Compose and
> reflection keep rules require it — so R8 only renames library code and compiler-made
> lambdas. Its `mapping.txt` contains almost no meaningful ground truth. Since we never
> *run* the result, we instead compile the app normally and obfuscate only its own
> compiled classes under our minimal rules (`samples/r8-rules-app.pro`).

Windows PowerShell, from any folder:

```powershell
# 0. Platform the app compiles against (check compileSdk in its build files)
$env:JAVA_HOME = "C:\Program Files\Microsoft\jdk-21.0.12.101-hotspot"
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
& "$env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat" "platforms;android-35"

# 1. Get and build the app (first build downloads Gradle + deps, ~10-15 min)
git clone --depth 1 https://github.com/android/architecture-samples.git realapp
cd realapp
"sdk.dir=" + ($env:ANDROID_HOME -replace '\\','/') | Out-File local.properties -Encoding ascii
.\gradlew.bat :app:assembleRelease --no-daemon

# 2. Obfuscate ONLY the app's compiled classes with our rules -> DEX + mapping.txt
cd C:\Users\aaxis\OneDrive\Desktop\dexObfuscatorProject
$B = "...\realapp\app\build"
python tools\build_dataset.py `
    --classes "$B\tmp\kotlin-classes\release" "$B\intermediates\javac\release\compileReleaseJavaWithJavac\classes" `
    --rules samples\r8-rules-app.pro --out out\todo_ds

# 3. De-obfuscate + evaluate (-u streams progress; --max-classes bounds LLM time)
python -u -m dex_deob run out\todo_ds\classes.dex --out out\todo_run --model llama3:8b --max-classes 25 -v
python -m dex_deob eval --out out\todo_run --mapping out\todo_ds\mapping.txt `
    --classpath "$env:ANDROID_HOME\platforms\android-35\android.jar"
```

For a Java-only app, the compiled classes are usually just
`app\build\intermediates\javac\release\...\classes`.

### Ground-truth integrity safeguards (built in)

These all bit us on the first real-app attempt; the pipeline now handles them:

| Problem | Effect | Safeguard |
|---|---|---|
| JADX renames to avoid collisions (`y`→`p080y`, `a`→`f1a`) | names no longer match `mapping.txt` | JADX runs with `--rename-flags none` |
| JADX restores names from Kotlin metadata | **original names leak into the input** | Kotlin-metadata renaming disabled |
| R8 mixed-case names (`A` vs `a`) | files overwrite each other on Windows/macOS | `-dontusemixedcaseclassnames` in rules |
| Coroutine `@DebugMetadata`, Hilt aggregation annotations, Compose trace strings | **original names leak** | stripped from what the model sees |
| Huge library files (one was 11.5 MB) | regex extraction hangs | files > 80 KB skipped when indexing |

**Remaining, by design:** some original names still appear in *runtime string
literals* — Kotlin data-class `toString()` (`"LocalTask(id=" + …`), Hilt ViewModel keys,
Room schema strings. R8 never rewrites string contents, so these are in every real
production APK and an attacker sees them too. On the TODO app, 13 of 84 renamed class
names are visible this way; report results with that caveat.

Caveats on real apps: most decompiled classes won't compile standalone (their
libraries aren't on the classpath), so re-compilability counts only the files that
compiled before renaming.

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
