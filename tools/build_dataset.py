"""Build a ground-truth de-obfuscation dataset with R8.

Pipeline:  .java  --javac-->  .class  --jar-->  input.jar  --R8-->  classes.dex + mapping.txt

This is the "obfuscation testbed" from the proposal (slide 6): build reproducible
obfuscated binaries from source so that mapping.txt gives the true name behind
every obfuscated identifier. The emitted DEX feeds the de-obfuscation pipeline;
mapping.txt feeds `dex_deob eval`.

Requires the Android SDK (android.jar for the R8 library, and R8 itself, which
ships inside build-tools' lib/d8.jar). Point --sdk at the SDK root or set
ANDROID_HOME / ANDROID_SDK_ROOT.

Example:
    python tools/build_dataset.py --src samples/app_src --rules samples/r8-rules.pro --out out/dataset
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def _find_sdk(explicit: str | None) -> Path:
    for cand in (explicit, os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"),
                 os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk")):
        if cand and Path(cand).is_dir():
            return Path(cand)
    sys.exit("Android SDK not found. Pass --sdk or set ANDROID_HOME.")


def _latest(dir_: Path) -> Path:
    items = sorted((p for p in dir_.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not items:
        sys.exit(f"Nothing installed under {dir_}")
    return items[-1]


def _api_level(name: str) -> float:
    """'android-36' -> 36, 'android-37.0' -> 37.0, '36.0.0' -> 36; unknown -> 0."""
    m = re.search(r"(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def _android_jar(sdk: Path) -> Path:
    platforms = sdk / "platforms"
    if not platforms.is_dir():
        sys.exit(f"No platforms installed under {platforms}. Run sdkmanager \"platforms;android-34\".")
    # The newest platform R8 knows: an R8 older than the platform has no API data
    # for it and crashes on some classes (seen: build-tools 36 R8 + android-37 on
    # LibreTorrent, an internal NullPointerException in its API database).
    r8_level = int(_api_level(_latest(sdk / "build-tools").name)) if (sdk / "build-tools").is_dir() else 10**6
    usable = [p for p in platforms.iterdir() if p.is_dir() and (p / "android.jar").exists()
              and int(_api_level(p.name)) <= r8_level]
    if not usable:
        sys.exit(f"No platform at or below API {r8_level} (the installed R8's level) under {platforms}.")
    jar = max(usable, key=lambda p: _api_level(p.name)) / "android.jar"
    if not jar.exists():
        sys.exit(f"android.jar missing at {jar}")
    return jar


def _r8_jar(sdk: Path) -> Path:
    bt = sdk / "build-tools"
    if not bt.is_dir():
        sys.exit(f"No build-tools installed under {bt}. Run sdkmanager \"build-tools;34.0.0\".")
    jar = _latest(bt) / "lib" / "d8.jar"   # d8.jar bundles R8 (com.android.tools.r8.R8)
    if not jar.exists():
        sys.exit(f"R8 (d8.jar) missing at {jar}")
    return jar


def _run(cmd: list[str], **kw) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    inputs = ap.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--src", help="directory of .java sources (compiled with javac)")
    inputs.add_argument("--classes", nargs="+",
                        help="already-compiled .class directories, e.g. a Gradle app's "
                             "tmp/kotlin-classes/release and intermediates/javac/... dirs")
    ap.add_argument("--rules", required=True, help="R8 keep-rules .pro file")
    ap.add_argument("--out", default="out/dataset", help="output directory")
    ap.add_argument("--sdk", help="Android SDK root (else ANDROID_HOME / default)")
    ap.add_argument("--javac", default="javac")
    ap.add_argument("--jar", default="jar")
    ap.add_argument("--java", default="java")
    args = ap.parse_args()

    sdk = _find_sdk(args.sdk)
    android_jar = _android_jar(sdk)
    r8_jar = _r8_jar(sdk)
    print(f"SDK:        {sdk}")
    print(f"android.jar {android_jar}")
    print(f"R8:         {r8_jar}")

    out = Path(args.out)
    classes = out / "classes"
    if out.exists():
        shutil.rmtree(out)
    classes.mkdir(parents=True)

    if args.src:
        # 1a) compile hand-written sources
        java_files = [str(p) for p in Path(args.src).rglob("*.java")]
        if not java_files:
            sys.exit(f"No .java under {args.src}")
        _run([args.javac, "-d", str(classes), *java_files])
    else:
        # 1b) take a real app's already-compiled classes. Only the app's own code
        # goes in; its libraries are left out, so R8 renames exactly the app code
        # (the part with meaningful ground-truth names).
        n = 0
        for d in args.classes:
            d = Path(d)
            if not d.is_dir():
                sys.exit(f"Not a directory: {d}")
            for f in d.rglob("*.class"):
                target = classes / f.relative_to(d)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, target)
                n += 1
        print(f"collected {n} .class files")

    # 2) jar
    input_jar = out / "input.jar"
    _run([args.jar, "--create", "--file", str(input_jar), "-C", str(classes), "."])

    # 3) R8 obfuscate -> DEX + mapping.txt
    mapping = out / "mapping.txt"
    _run([
        args.java, "-cp", str(r8_jar), "com.android.tools.r8.R8",
        "--release",
        "--min-api", "26",
        "--lib", str(android_jar),
        "--output", str(out),
        "--pg-map-output", str(mapping),
        "--pg-conf", str(args.rules),
        str(input_jar),
    ])

    dex = out / "classes.dex"
    print("\nDataset built:")
    print(f"  DEX:     {dex}  ({'ok' if dex.exists() else 'MISSING'})")
    print(f"  mapping: {mapping}  ({'ok' if mapping.exists() else 'MISSING'})")
    print(f"\nNext:\n  python -m dex_deob run {dex} --out out/run --model llama3:8b")
    print(f"  python -m dex_deob eval --out out/run --mapping {mapping}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
