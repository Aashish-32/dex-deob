"""Turn a cloned open-source Android app into an evaluation dataset.

    clone -> compile the app's own classes (Gradle) -> collect class dirs and the
    library classpath -> obfuscate ONLY the app's classes with R8 under our rules
    -> classes.dex + mapping.txt (+ libs.txt for the recompile check)

Only the compile step runs (no signing, no packaging, no app-level R8), so old or
heavily-configured projects break less often. We obfuscate the compiled classes
ourselves because a stock release build keeps most meaningful names (see
docs/REALAPPS.md).

Example:
    python tools/prepare_real_app.py --app C:/tmp/markor --out out/markor_ds --prefer default
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def gradle(app: Path, *args: str, capture: bool = False) -> subprocess.CompletedProcess:
    gw = app / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gw), "--no-daemon", "--console=plain", *args]
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=app, text=True, capture_output=capture,
                          encoding="utf-8", errors="replace")


def pick_variant(app: Path, module: str, prefer: str | None) -> str:
    """Find `compile<Variant>ReleaseJavaWithJavac`; return '<variant>Release' (camel)."""
    out = gradle(app, "-q", f":{module}:tasks", "--all", capture=True)
    tasks = sorted(set(re.findall(r"^(compile(\w*)ReleaseJavaWithJavac)\b", out.stdout, re.M)))
    if not tasks:
        sys.exit("No compile*ReleaseJavaWithJavac task found:\n" + out.stdout[-2000:] + out.stderr[-2000:])
    flavors = [t[1] for t in tasks]
    print("release variants:", flavors or ["(none)"])
    if prefer:
        for f in flavors:
            if prefer.lower() in f.lower():
                return (f[0].lower() + f[1:] + "Release") if f else "release"
    f = min(flavors, key=len)
    return (f[0].lower() + f[1:] + "Release") if f else "release"


def class_dirs(app: Path, module: str, variant: str) -> list[Path]:
    """The app's own compiled-class directories for `variant` (Java + Kotlin)."""
    b = app / module / "build"
    found: list[Path] = []
    for pattern in (f"intermediates/javac/{variant}/**/classes",
                    f"tmp/kotlin-classes/{variant}",
                    f"intermediates/built_in_kotlinc/{variant}/**/classes"):
        for d in b.glob(pattern):
            if d.is_dir() and any(d.rglob("*.class")):
                found.append(d)
    return found


def r_jars(app: Path, module: str, variant: str) -> list[Path]:
    """The generated R.jar (resource IDs) for `variant`. Decompiled code references
    R.string.x etc.; R is never obfuscated, so it belongs on the compile
    classpath like a library. Older AGP: compile_and_runtime_not_namespaced_r_class_jar,
    newer AGP: compile_r_class_jar or compile_and_runtime_r_class_jar."""
    b = app / module / "build" / "intermediates"
    return sorted({p for pat in ("compile_and_runtime_not_namespaced_r_class_jar", "compile_r_class_jar",
                               "compile_and_runtime_r_class_jar")
                   for p in b.glob(f"{pat}/{variant}/**/R.jar")})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", required=True, help="cloned app repository")
    ap.add_argument("--out", required=True, help="dataset output dir")
    ap.add_argument("--module", default="app")
    ap.add_argument("--prefer", help="substring of the flavor to use, e.g. 'default' or 'foss'")
    ap.add_argument("--rules", default=str(ROOT / "samples" / "r8-rules-app.pro"))
    args = ap.parse_args()

    app, out = Path(args.app).resolve(), Path(args.out).resolve()
    sdk = os.environ.get("ANDROID_HOME") or os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk")
    (app / "local.properties").write_text("sdk.dir=" + sdk.replace("\\", "/") + "\n", encoding="ascii")

    variant = pick_variant(app, args.module, args.prefer)
    print("variant:", variant)
    task = f":{args.module}:compile{variant[0].upper() + variant[1:]}JavaWithJavac"
    if gradle(app, task).returncode != 0:
        sys.exit(f"Gradle compile failed: {task}")

    dirs = class_dirs(app, args.module, variant)
    if not dirs:
        sys.exit("Compiled, but no class directories found under build/")
    print("class dirs:", *dirs, sep="\n  ")

    cp = gradle(app, "-q", "--no-configuration-cache", "-I", str(ROOT / "tools" / "print_classpath.gradle"),
                f"-PcpConfig={variant}CompileClasspath", f":{args.module}:printReleaseClasspath", capture=True)
    jars = [l[3:] for l in cp.stdout.splitlines() if l.startswith("CP:")]
    jars += [str(p) for p in r_jars(app, args.module, variant)]
    out.mkdir(parents=True, exist_ok=True)
    (out.parent / f"{out.name}_libs.txt").write_text("\n".join(jars) + "\n", encoding="utf-8")
    print(f"library jars: {len(jars)}  -> {out.parent / f'{out.name}_libs.txt'}")

    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_dataset.py"), "--classes", *map(str, dirs),
                        "--rules", args.rules, "--out", str(out)])
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
