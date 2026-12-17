"""A simple non-LLM baseline for field names: name each field after its declared type.

R8 renames a field but not the library types it holds, so a field of type `TextView`
is often called `textView`. This baseline predicts lowerCamel(type) for every field
whose declared type is a readable (non-obfuscated, non-primitive) class, and makes no
prediction otherwise. It is scored on the same fields as the model, from the saved
full-app runs (per_name_B2_r1.json + the decompiled skeleton), so no model is run.

  python tools/type_name_baseline.py --full <full_eval> --model qwen3_6_27b --out docs/baseline.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dex_deob.context.ts_backend import find_type, parse, text  # noqa: E402
from summarize_full import APPS  # noqa: E402

PRIMITIVES = {"int", "long", "short", "byte", "char", "float", "double", "boolean", "void",
              "String", "Object", "CharSequence", "Integer", "Long", "Boolean", "Float", "Double"}
OBFUSCATED = re.compile(r"^[a-z][a-z0-9]{0,2}$")


def simple_type(t: str) -> str:
    t = re.sub(r"<.*>", "", t).replace("[]", "").strip()
    return t.split(".")[-1].split("$")[-1]


def guess(type_name: str) -> str | None:
    s = simple_type(type_name)
    if not s or s in PRIMITIVES or OBFUSCATED.match(s) or not s[0].isupper():
        return None
    return s[0].lower() + s[1:]


class Skeleton:
    def __init__(self, root: Path) -> None:
        self.root = root / "skeleton" / "sources"
        if not self.root.exists():
            self.root = root / "skeleton"
        self.cache: dict[str, tuple] = {}

    def field_types(self, cls: str) -> dict[str, str]:
        """Field name -> declared type text, for the (possibly nested) class `cls`."""
        if cls in self.cache:
            return self.cache[cls]
        top = cls.split("$")[0]
        f = self.root / (top.replace(".", "/") + ".java")
        out: dict[str, str] = {}
        if f.exists():
            tree, data = parse(f.read_text(encoding="utf-8", errors="replace"))
            decl = find_type(tree, data, cls.split("$")[-1].split(".")[-1])
            body = decl.child_by_field_name("body") if decl is not None else None
            for m in (body.named_children if body is not None else []):
                if m.type == "field_declaration":
                    ty = m.child_by_field_name("type")
                    for d in m.children_by_field_name("declarator"):
                        nm = d.child_by_field_name("name")
                        if nm is not None and ty is not None:
                            out[text(nm, data)] = text(ty, data)
        self.cache[cls] = out
        return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", required=True)
    ap.add_argument("--model", default="qwen3_6_27b")
    ap.add_argument("--out", default="docs/baseline.md")
    args = ap.parse_args()
    rows, tot = [], [0, 0, 0, 0, 0]   # fields, covered, baseline hits, model hits (all), model hits (covered)
    for app, (name, _) in APPS.items():
        run = Path(args.full) / f"{app}__{args.model}"
        f = run / "per_name_B2_r1.json"
        if not f.exists():
            continue
        sk = Skeleton(run)
        n = cov = bh = mh = mhc = 0
        for r in json.loads(f.read_text(encoding="utf-8")):
            if r["kind"] != "field":
                continue
            n += 1
            ok = r["new"] == r["truth"]
            mh += ok
            g = guess(sk.field_types(r["class"]).get(r["old"], ""))
            if g:
                cov += 1; mhc += ok; bh += g == r["truth"]
        rows.append((name, n, cov, bh, mh, mhc))
        for i, v in enumerate((n, cov, bh, mh, mhc)):
            tot[i] += v
    pct = lambda a, b: f"{100 * a / b:.1f}%" if b else "–"
    lines = ["# Type-name baseline for fields", "",
             "Baseline: name a field lowerCamel(its declared type) when the type is a readable class "
             f"(e.g. `TextView` → `textView`). Model: `{args.model}`, B2. Exact match on fields.", "",
             "| App | Fields | Baseline applies | Baseline exact (all fields) | Model exact (all fields) "
             "| Baseline exact (where it applies) | Model exact (where it applies) |",
             "|---|---|---|---|---|---|---|"]
    for name, n, cov, bh, mh, mhc in rows + [("**All apps (pooled)**", *tot)]:
        lines.append(f"| {name} | {n:,} | {pct(cov, n)} | {pct(bh, n)} | {pct(mh, n)} | {pct(bh, cov)} | {pct(mhc, cov)} |")
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
