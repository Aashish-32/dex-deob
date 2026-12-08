"""Smoke tests for the no-external-tool paths of the pipeline."""

from pathlib import Path

import pytest

from dex_deob.config import ContextOptions, LLMOptions
from dex_deob.context.ast_slicer import AstSlicer
from dex_deob.context.naming import is_obfuscated_name
from dex_deob.context.sdk_anchors import find_sdk_anchors
from dex_deob.datasets.mapping import parse_mapping
from dex_deob.phase2_skin.llm_client import EchoClient, recover_class
from dex_deob.phase2_skin.schema import parse_rename_response
from dex_deob.reassembly.renamer import Renamer
from dex_deob.types import Identifier, IdentifierKind, Rename

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "obfuscated"


def test_is_obfuscated_name():
    assert is_obfuscated_name("a")
    assert is_obfuscated_name("b")
    assert is_obfuscated_name("aa")
    assert not is_obfuscated_name("onCreate")
    assert not is_obfuscated_name("NetworkManager")
    assert not is_obfuscated_name("id")


def test_find_sdk_anchors():
    src = "HttpURLConnection c; java.net.URL d; conn.setRequestProperty(\"Authorization\", c);"
    anchors = find_sdk_anchors(src)
    assert "java.net.URL" in anchors
    assert "HttpURLConnection" in anchors


def test_slicer_indexes_sample_and_finds_identifiers():
    slicer = AstSlicer(ContextOptions()).index_dir(SAMPLES)
    assert "com.example.a" in slicer.classes
    slice_ = slicer.slice("com.example.a")
    names = {i.name for i in slice_.identifiers}
    assert "b" in names          # method
    assert "c" in names or "d" in names  # field
    assert any("URL" in a or "java.net" in a for a in slice_.sdk_anchors)


@pytest.mark.parametrize("parser", ["javalang", "treesitter"])
def test_slicer_backends_agree_on_sample(parser):
    slicer = AstSlicer(ContextOptions(parser=parser)).index_dir(SAMPLES)
    names = {(i.kind.value, i.name) for i in slicer.slice("com.example.a").identifiers}
    assert names == {("class", "a"), ("method", "b"), ("field", "c"), ("field", "d")}


def test_treesitter_survives_kotlin_mangled_names(tmp_path):
    # JADX keeps Kotlin-mangled names like Text--4IGK_g (illegal in Java). javalang
    # rejects the whole file and drops to regex; tree-sitter isolates the bad call
    # in an ERROR node and still finds every member — and no locals.
    pkg = tmp_path / "a"
    pkg.mkdir()
    (pkg / "b.java").write_text(
        "package a;\n"
        "public final class b {\n"
        "    private int c;\n"
        "    public void d(String s) { Mac mac = null; TextKt.Text--4IGK_g(s); }\n"
        "}\n",
        encoding="utf-8",
    )
    slicer = AstSlicer(ContextOptions(parser="treesitter")).index_dir(tmp_path)
    names = {(i.kind.value, i.name) for i in slicer.slice("a.b").identifiers}
    assert names == {("class", "b"), ("field", "c"), ("method", "d")}   # no `mac` local


def test_schema_parse():
    ids = [Identifier(IdentifierKind.METHOD, "b", "com.example.a")]
    raw = '{"renames":[{"old":"b","new":"sendAuthRequest","confidence":0.9}]}'
    renames = parse_rename_response(raw, ids)
    assert len(renames) == 1
    assert renames[0].new_name == "sendAuthRequest"


def test_schema_parse_keeps_one_rename_per_identifier():
    # Several candidates for the same old name must collapse to the best one,
    # otherwise the similarity metric scores the identifier multiple times.
    ids = [Identifier(IdentifierKind.METHOD, "b", "com.example.a")]
    raw = ('{"renames":[{"old":"b","new":"getMenu","confidence":0.4},'
           '{"old":"b","new":"sendRequest","confidence":0.9},'
           '{"old":"b","new":"getView","confidence":0.6}]}')
    renames = parse_rename_response(raw, ids)
    assert len(renames) == 1
    assert renames[0].new_name == "sendRequest"


def test_schema_parse_rejects_unknown_and_invalid():
    ids = [Identifier(IdentifierKind.METHOD, "b", "com.example.a")]
    raw = '{"renames":[{"old":"zzz","new":"x","confidence":1},{"old":"b","new":"1bad","confidence":1}]}'
    assert parse_rename_response(raw, ids) == []


def test_echo_client_end_to_end_on_slice():
    slicer = AstSlicer(ContextOptions()).index_dir(SAMPLES)
    slice_ = slicer.slice("com.example.a")
    client = EchoClient(LLMOptions(backend="echo"))
    result = recover_class(client, slice_)
    assert result.error is None
    assert len(result.renames) >= 1


def test_renamer_preserves_strings_and_comments():
    src = 'class a { String c = "a"; /* a */ void b(){} }'
    renames = [
        Rename(Identifier(IdentifierKind.CLASS, "a"), "Net", 1.0),
        Rename(Identifier(IdentifierKind.METHOD, "b"), "send", 1.0),
    ]
    out = Renamer(0.5).rewrite_source(src, {"a": "Net", "b": "send"})
    assert "class Net" in out
    assert "void send()" in out
    assert '"a"' in out          # string literal untouched
    assert "/* a */" in out      # comment untouched


def test_renamer_renames_public_class_file(tmp_path):
    src = tmp_path / "src" / "com" / "example"
    src.mkdir(parents=True)
    (src / "a.java").write_text("package com.example;\npublic class a { void b() {} }", encoding="utf-8")
    renames = [
        Rename(Identifier(IdentifierKind.CLASS, "a", "com.example.a"), "ApiClient", 0.9),
        Rename(Identifier(IdentifierKind.METHOD, "b", "com.example.a"), "fetch", 0.9),
    ]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    out = dst / "com" / "example" / "ApiClient.java"
    assert out.exists()                      # file renamed to match public class
    assert not (dst / "com" / "example" / "a.java").exists()
    assert "public class ApiClient" in out.read_text(encoding="utf-8")


def test_private_members_are_scoped_per_class(tmp_path):
    # Two unrelated classes each have a private field named `d`; they must NOT
    # collapse to the same new name.
    pkg = tmp_path / "src" / "com" / "example"
    pkg.mkdir(parents=True)
    (pkg / "a.java").write_text("package com.example;\npublic class a { private int d; }", encoding="utf-8")
    (pkg / "b.java").write_text("package com.example;\npublic class b { private int d; }", encoding="utf-8")

    renames = [
        Rename(Identifier(IdentifierKind.FIELD, "d", "com.example.a", private=True), "userId", 0.9),
        Rename(Identifier(IdentifierKind.FIELD, "d", "com.example.b", private=True), "sessionCount", 0.9),
    ]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)

    a_src = (dst / "com" / "example" / "a.java").read_text(encoding="utf-8")
    b_src = (dst / "com" / "example" / "b.java").read_text(encoding="utf-8")
    assert "private int userId;" in a_src
    assert "sessionCount" not in a_src          # class b's rename did not leak into a
    assert "private int sessionCount;" in b_src
    assert "userId" not in b_src


def test_field_sharing_class_name_renamed_without_corrupting_class(tmp_path):
    # The AST pass distinguishes a field named like its own class: the field is
    # renamed, the class token is left intact. A flat name map cannot do this.
    pkg = tmp_path / "src" / "com" / "example"
    pkg.mkdir(parents=True)
    (pkg / "a.java").write_text("package com.example;\npublic class a { private int a; }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.FIELD, "a", "com.example.a", private=True), "userId", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    out = (dst / "com" / "example" / "a.java").read_text(encoding="utf-8")
    assert "public class a" in out          # class token intact
    assert "private int userId;" in out     # field correctly renamed, no collision


def test_class_field_method_sharing_name_renamed_independently(tmp_path):
    # The real R8 case: a class `b`, a field `b`, and a method `b()` all share the
    # name. The AST pass must rename each to a different name without collision.
    pkg = tmp_path / "src" / "a"
    pkg.mkdir(parents=True)
    src = (
        "package a;\n"
        "public class b {\n"
        "    private int b = 0;\n"
        "    public b() {}\n"
        "    public int b(int x) { this.b = x; return this.b; }\n"
        "}\n"
    )
    (pkg / "b.java").write_text(src, encoding="utf-8")
    renames = [
        Rename(Identifier(IdentifierKind.CLASS, "b", "a.b"), "Timer", 0.9),
        Rename(Identifier(IdentifierKind.FIELD, "b", "a.b", private=True), "millis", 0.9),
        Rename(Identifier(IdentifierKind.METHOD, "b", "a.b"), "setMillis", 0.9),
    ]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    out = (dst / "a" / "Timer.java").read_text(encoding="utf-8")   # file retargeted
    assert "public class Timer" in out
    assert "private int millis = 0;" in out
    assert "public Timer()" in out                 # constructor renamed with class
    assert "public int setMillis(int x)" in out
    assert "this.millis = x;" in out
    assert "return this.millis;" in out


def test_same_simple_name_in_two_packages_renamed_independently(tmp_path):
    # Real R8 output reuses `a` in every package. Renaming x.a must not touch
    # y.a, and a fully-qualified reference to x.a must follow the rename.
    root = tmp_path / "src"
    (root / "x").mkdir(parents=True)
    (root / "y").mkdir(parents=True)
    (root / "x" / "a.java").write_text("package x;\npublic class a { public static int K = 1; }", encoding="utf-8")
    (root / "y" / "a.java").write_text(
        "package y;\npublic class a { int v = x.a.K; x.a ref; }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.CLASS, "a", "x.a"), "Config", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    assert (dst / "x" / "Config.java").exists()
    ya = (dst / "y" / "a.java").read_text(encoding="utf-8")
    assert "public class a" in ya                     # y.a untouched
    assert "x.Config.K" in ya and "x.Config ref" in ya  # qualified refs follow


def test_class_name_collision_in_package_is_avoided(tmp_path):
    root = tmp_path / "src" / "p"
    root.mkdir(parents=True)
    for n in ("a", "b"):
        (root / f"{n}.java").write_text(f"package p;\npublic class {n} {{}}", encoding="utf-8")
    renames = [
        Rename(Identifier(IdentifierKind.CLASS, "a", "p.a"), "Helper", 0.9),
        Rename(Identifier(IdentifierKind.CLASS, "b", "p.b"), "Helper", 0.6),   # would collide
    ]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    assert (dst / "p" / "Helper.java").exists() and (dst / "p" / "b.java").exists()
    assert len(list((dst / "p").glob("*.java"))) == 2          # nothing overwritten


def test_public_members_stay_global(tmp_path):
    # A public method renamed in its defining class must also update at its call
    # site in another class, or that class won't compile.
    pkg = tmp_path / "src" / "com" / "example"
    pkg.mkdir(parents=True)
    (pkg / "a.java").write_text("package com.example;\npublic class a { public void b() {} }", encoding="utf-8")
    (pkg / "c.java").write_text(
        "package com.example;\npublic class c { void run(a x) { x.b(); } }", encoding="utf-8"
    )
    renames = [Rename(Identifier(IdentifierKind.METHOD, "b", "com.example.a", private=False), "fetch", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)

    assert "void fetch()" in (dst / "com" / "example" / "a.java").read_text(encoding="utf-8")
    assert "x.fetch();" in (dst / "com" / "example" / "c.java").read_text(encoding="utf-8")


def test_debug_metadata_is_stripped_from_model_input():
    from dex_deob.context.ast_slicer import strip_name_leaking_annotations

    src = (
        'package a;\n'
        '@DebugMetadata(c = "com.x.DefaultTaskRepository", f = "Repo.kt", '
        'l = {12, 13}, m = "refresh(x)", n = {}, s = {})\n'
        'final class b { void c() {} }\n'
    )
    out = strip_name_leaking_annotations(src)
    assert "DefaultTaskRepository" not in out
    assert "refresh" not in out
    assert "final class b { void c() {} }" in out   # code itself untouched


def test_mapping_parse_real_r8_formats(tmp_path):
    # Formats real R8 output uses, which an earlier parser silently skipped:
    # line-numbered methods, Kotlin names with '-', inline frames, and a field
    # and a method sharing one obfuscated name.
    p = tmp_path / "mapping.txt"
    p.write_text(
        "com.x.TaskRepo -> a.v:\n"
        "    java.lang.String title -> a\n"
        "    0:5:java.lang.String refresh(java.lang.String):21:22 -> a\n"
        "    6:9:java.lang.String refresh(java.lang.String):23:23 -> a\n"
        "    1:3:void com.x.Util.helper():10:12 -> b\n"
        "    1:3:void save():40 -> b\n"
        "    kotlin.jvm.functions.Function2 lambda-1 -> c\n"
        "com.x.Task-IA -> a.w:\n",
        encoding="utf-8",
    )
    m = parse_mapping(p)
    assert m.original_member("a.v", "a", "field") == "title"
    assert m.original_member("a.v", "a", "method") == "refresh"
    assert m.original_member("a.v", "b", "method") == "save"       # inline frame skipped
    assert m.original_member("a.v", "c") == "lambda-1"
    assert m.original_class("a.w") == "com.x.Task-IA"


def test_mapping_parse():
    m = parse_mapping(SAMPLES.parent / "mapping.txt")
    assert m.original_class("com.example.a") == "com.example.NetworkManager"
    assert m.original_member("com.example.a", "b") == "sendAuthRequest"
    assert m.original_member("com.example.a", "c") == "authToken"


def test_static_member_through_class_path_is_renamed(tmp_path):
    # `c.v.c.ordinal()` reaches enum constant `c` of class c.v through its full
    # class path; renaming the constant must update this reference too.
    root = tmp_path / "src"
    (root / "c").mkdir(parents=True)
    (root / "x").mkdir(parents=True)
    (root / "c" / "v.java").write_text("package c;\npublic enum v { b, c }", encoding="utf-8")
    (root / "x" / "a.java").write_text(
        "package x;\npublic class a { int f() { return c.v.c.ordinal(); } }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.FIELD, "c", "c.v"), "CHECKLIST", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    assert "c.v.CHECKLIST.ordinal()" in (dst / "x" / "a.java").read_text(encoding="utf-8")


def test_bare_static_field_renamed_but_shadowing_local_kept(tmp_path):
    # JADX writes static fields bare (`if (c == null) c = new b(x)`), and R8 puts
    # a class named `c` beside a field named `c`. The bare uses must follow the
    # field's rename; a local of the same name in another method must not.
    root = tmp_path / "src"
    root.mkdir()
    (root / "c.java").write_text("class c { }", encoding="utf-8")
    (root / "b.java").write_text(
        "class b {\n"
        "    private static b c;\n"
        "    static synchronized b a() { if (c == null) { c = new b(); } return c; }\n"
        "    int d() { int c = 2; return c; }\n"
        "}", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.FIELD, "c", "b"), "instance", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    out = (dst / "b.java").read_text(encoding="utf-8")
    assert "private static b instance;" in out
    assert "if (instance == null) { instance = new b(); } return instance;" in out
    assert "int c = 2; return c;" in out          # the local is untouched


def test_variable_named_like_its_type(tmp_path):
    # R8's `private final a a;` and `void f(a a)`: the type token must get the
    # class rename and the variable token the field rename (or stay, for a param).
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.java").write_text("class a { }", encoding="utf-8")
    (root / "k.java").write_text(
        "class k {\n"
        "    private final a a;\n"
        "    k(a a) { this.a = a; }\n"
        "}", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.CLASS, "a", "a"), "TaskDao", 0.9),
               Rename(Identifier(IdentifierKind.FIELD, "a", "k"), "taskDao", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    out = (dst / "k.java").read_text(encoding="utf-8")
    assert "private final TaskDao taskDao;" in out
    assert "k(TaskDao a) { this.taskDao = a; }" in out


def test_override_groups_share_one_name_and_super_calls_follow(tmp_path):
    # The model named an interface method and its implementation differently,
    # and named only the superclass side of an override. Each override group
    # must end up with one name (the most confident), and super.m() must follow.
    root = tmp_path / "src"
    (root / "p").mkdir(parents=True)
    (root / "p" / "f.java").write_text("package p;\npublic interface f { String a(String s); }", encoding="utf-8")
    (root / "p" / "g.java").write_text(
        "package p;\npublic class g implements f { public String a(String s) { return s; } }", encoding="utf-8")
    (root / "p" / "b.java").write_text("package p;\npublic class b { void n() { } }", encoding="utf-8")
    (root / "p" / "c.java").write_text(
        "package p;\npublic class c extends b { void n() { super.n(); } void k() { n(); } }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.METHOD, "a", "p.f"), "formatText", 0.9),
               Rename(Identifier(IdentifierKind.METHOD, "a", "p.g"), "convert", 0.6),
               Rename(Identifier(IdentifierKind.METHOD, "n", "p.b"), "initialize", 0.8)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    assert "String formatText(String s);" in (dst / "p" / "f.java").read_text(encoding="utf-8")
    assert "public String formatText(String s)" in (dst / "p" / "g.java").read_text(encoding="utf-8")
    sub = (dst / "p" / "c.java").read_text(encoding="utf-8")
    assert "void initialize() { super.initialize(); }" in sub
    assert "void k() { initialize(); }" in sub


def test_static_call_not_misread_as_class_path_and_private_skipped(tmp_path):
    # `a.a(x)` is class p.a's static method a, not class `a.a`; and from another
    # class, `obj.c` means the superclass's accessible c, not the subclass's
    # private c (R8 reuses the letter).
    root = tmp_path / "src"
    for d in ("p", "a"):
        (root / d).mkdir(parents=True)
    (root / "a" / "a.java").write_text("package a;\npublic class a { }", encoding="utf-8")
    (root / "p" / "a.java").write_text("package p;\npublic class a { public static int a(int x) { return x; } }",
                                       encoding="utf-8")
    (root / "p" / "s.java").write_text("package p;\npublic class s { int c; }", encoding="utf-8")
    (root / "p" / "t.java").write_text("package p;\npublic class t extends s { private int c; }", encoding="utf-8")
    (root / "p" / "u.java").write_text(
        "package p;\npublic class u { int f(t obj) { return a.a(obj.c); } }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.CLASS, "a", "a.a"), "ColorPalette", 0.9),
               Rename(Identifier(IdentifierKind.CLASS, "a", "p.a"), "Hotp", 0.9),
               Rename(Identifier(IdentifierKind.FIELD, "c", "p.s"), "count", 0.9),
               Rename(Identifier(IdentifierKind.FIELD, "c", "p.t"), "cache", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, renames)
    assert "return Hotp.a(obj.count);" in (dst / "p" / "u.java").read_text(encoding="utf-8")


def test_reserved_words_are_never_applied(tmp_path):
    # The model once named a field `default`; one such syntax error in a central
    # class failed every file depending on it. Reserved words must be rejected at
    # parse time and by the renamer (for renames saved earlier). Contextual
    # keywords stay legal for members.
    ids = [Identifier(IdentifierKind.FIELD, "g3", "c.m"), Identifier(IdentifierKind.FIELD, "h", "c.m"),
           Identifier(IdentifierKind.CLASS, "m", "c.m")]
    raw = ('{"renames": [{"old": "g3", "new": "default", "confidence": 1.0},'
           ' {"old": "h", "new": "record", "confidence": 0.9},'
           ' {"old": "m", "new": "record", "confidence": 0.9}]}')
    got = {(r.identifier.name, r.new_name) for r in parse_rename_response(raw, ids)}
    assert got == {("h", "record")}

    root = tmp_path / "src"
    (root / "c").mkdir(parents=True)
    (root / "c" / "m.java").write_text("package c;\npublic class m { public static final String g3 = \"d\"; }",
                                       encoding="utf-8")
    dst = tmp_path / "dst"
    Renamer(0.5).apply(root, dst, [Rename(ids[0], "default", 1.0)])
    assert "String g3 =" in (dst / "c" / "m.java").read_text(encoding="utf-8")


def test_enum_constants_not_mistaken_for_same_named_classes(tmp_path):
    # Package `c` has classes `c.c`, `c.d` and an enum `c.v` whose constants are
    # also named c, d. Renaming the classes must not rename the constants.
    root = tmp_path / "src" / "c"
    root.mkdir(parents=True)
    (root / "c.java").write_text("package c;\npublic class c {}", encoding="utf-8")
    (root / "d.java").write_text("package c;\npublic class d {}", encoding="utf-8")
    (root / "v.java").write_text("package c;\npublic enum v { a, b, c, d }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.CLASS, "c", "c.c"), "AppConfig", 0.9),
               Rename(Identifier(IdentifierKind.CLASS, "d", "c.d"), "Prefs", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    assert "public enum v { a, b, c, d }" in (dst / "c" / "v.java").read_text(encoding="utf-8")


def test_progress_roundtrip_and_stale_runs_ignored(tmp_path):
    from dex_deob.config import Config
    from dex_deob.pipeline import Pipeline
    from dex_deob.types import ClassResult

    apk = tmp_path / "app.dex"
    apk.write_bytes(b"dex")
    pipe = Pipeline(Config(out_dir=tmp_path / "out"))
    progress = tmp_path / "progress.jsonl"
    key = pipe._run_key(apk)
    res = ClassResult("com.x.a", [Rename(Identifier(IdentifierKind.FIELD, "b", "com.x.a", private=True), "token", 0.9)])
    pipe._save_progress(progress, key, res)
    pipe._save_progress(progress, "other-run", ClassResult("com.x.c", []))
    with progress.open("a", encoding="utf-8") as f:
        f.write('{"run": "cut short by a cra')          # partial line from a crash

    done = pipe._load_progress(progress, key)
    assert list(done) == ["com.x.a"]
    r = done["com.x.a"].renames[0]
    assert (r.identifier.kind, r.identifier.name, r.identifier.qualifier, r.identifier.private, r.new_name) == \
        (IdentifierKind.FIELD, "b", "com.x.a", True, "token")

    # a different model must not reuse this progress
    other = Pipeline(Config(out_dir=tmp_path / "out", llm=LLMOptions(model="llama3:8b")))
    assert other._load_progress(progress, other._run_key(apk)) == {}


def test_thinking_off_by_default_for_qwen3_family():
    from dex_deob.config import LLMOptions, effective_think

    assert LLMOptions().model == "qwen3.6:27b"
    for m in ("qwen3.6:27b", "qwen3:8b", "qwen3.5:9b"):
        assert effective_think(LLMOptions(model=m)) is False
    for m in ("qwen3-coder:30b", "qwen2.5-coder:32b", "llama3:8b"):
        assert effective_think(LLMOptions(model=m)) is None
    assert effective_think(LLMOptions(model="qwen3.6:27b", think=True)) is True


def test_compiler_generated_names_depend_on_context(tmp_path):
    from dex_deob.validation.metrics import ground_truth_pairs

    p = tmp_path / "mapping.txt"
    p.write_text(
        "com.x.Repo -> a.a:\n"
        '# {"id":"sourceFile","fileName":"Repo.kt"}\n'
        "    com.x.Repo INSTANCE -> a\n"
        "    java.lang.Object create(int) -> b\n"
        "com.x.Repo$load$1 -> a.b:\n"
        '# {"id":"sourceFile","fileName":"Repo.kt"}\n'
        "    int label -> a\n"
        "    java.lang.Object result -> b\n"
        "    java.lang.Object invokeSuspend(java.lang.Object) -> c\n"
        "com.x.Holder -> a.c:\n"
        '# {"id":"sourceFile","fileName":"Holder.java"}\n'
        "    com.x.Holder INSTANCE -> a\n"
        "    java.lang.String label -> b\n",
        encoding="utf-8",
    )
    m = parse_mapping(p)
    assert m.is_kotlin("a.a") and not m.is_kotlin("a.c")
    entries = [
        ("a.a", "field", "a", "x"),     # Kotlin object INSTANCE: generated
        ("a.a", "method", "b", "x"),    # developer's own create(): counts
        ("a.b", "field", "a", "x"),     # coroutine label: generated
        ("a.b", "field", "b", "x"),     # coroutine result: generated
        ("a.b", "method", "c", "x"),    # invokeSuspend: generated
        ("a.c", "field", "a", "x"),     # Java singleton INSTANCE: counts
        ("a.c", "field", "b", "x"),     # developer's own label field: counts
    ]
    pairs, missing, synthetic = ground_truth_pairs(entries, m)
    assert sorted(t for _, t in pairs) == ["INSTANCE", "create", "label"]
    assert (missing, synthetic) == (0, 4)
