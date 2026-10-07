"""Which files did renaming break, and why?

Compiles the skeleton (before) and skin (after) trees with the same classpath,
then reports the files that compiled before but not after, grouped by javac
error type, with examples. Used to drive re-assembler fixes.

Example:
    python tools/compile_diff.py --before out/run/skeleton/sources --after out/run/skin \
        --classpath "%ANDROID_HOME%/platforms/android-35/android.jar;@out/libs.txt"
"""

from __future__ import annotations

import argparse
import collections
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dex_deob.validation.compiler import _resolve_javac, resolve_classpath

_ERR = re.compile(r"^(.+?\.java):(\d+): error: (.+)$", re.MULTILINE)


def compile_errors(root: Path, cp: str | None, javac: str) -> dict[Path, list[tuple[int, str, str]]]:
    root = root.resolve()
    files = sorted(root.rglob("*.java"))
    out = Path(tempfile.mkdtemp(prefix="dexdeob-diff-"))
    args = ["-proc:none", "-nowarn", "-encoding", "UTF-8", "-Xmaxerrs", "1000000",
            "-XDshould-stop.ifError=FLOW", "-implicit:none", "-d", out.as_posix()]
    if cp:
        args += ["-cp", cp.replace("\\", "/")]
    args += [f.as_posix() for f in files]
    (out / "args.txt").write_text("\n".join(f'"{a}"' for a in args), encoding="utf-8")
    p = subprocess.run([javac, f"@{out / 'args.txt'}"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    text = p.stdout + p.stderr
    lines = text.splitlines()
    errs: dict[Path, list[tuple[int, str, str]]] = {f: [] for f in files}
    for i, line in enumerate(lines):
        m = _ERR.match(line)
        if m:
            src = lines[i + 1].strip() if i + 1 < len(lines) else ""
            errs.setdefault(Path(m.group(1)).resolve(), []).append((int(m.group(2)), m.group(3), src))
    shutil.rmtree(out, ignore_errors=True)
    return errs


def _key(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--classpath")
    ap.add_argument("--javac", default="javac")
    ap.add_argument("--examples", type=int, default=3)
    args = ap.parse_args()

    javac = _resolve_javac(args.javac)
    cp = resolve_classpath(args.classpath)
    before, after = Path(args.before), Path(args.after)
    eb, ea = compile_errors(before, cp, javac), compile_errors(after, cp, javac)
    ok_before = {_key(f, before) for f, e in eb.items() if not e}
    ok_after = {_key(f, after) for f, e in ea.items() if not e}
    print(f"compile before: {len(ok_before)}/{len(eb)}   after: {len(ok_after)}/{len(ea)}")
    print(f"files in before but missing after (renamed or overwritten): "
          f"{len({_key(f, before) for f in eb} - {_key(f, after) for f in ea})}")

    broke = {f: e for f, e in ea.items() if e and _key(f, after) in ok_before}
    print(f"compiled before, fail after (same path): {len(broke)}")
    kinds: dict[str, list] = collections.defaultdict(list)
    for f, errs in broke.items():
        for line, msg, src in errs:
            kind = re.sub(r"(symbol|method|variable|class)\s+\S+", r"\1 X", msg)[:80]
            kinds[kind].append((_key(f, after), line, msg, src))
    for kind, items in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
        print(f"\n[{len(items)}] {kind}")
        for path, line, msg, src in items[: args.examples]:
            print(f"    {path}:{line}: {msg}\n        {src[:150]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
