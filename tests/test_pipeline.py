"""Smoke tests for the no-external-tool paths of the pipeline."""

from pathlib import Path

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


def test_schema_parse():
    ids = [Identifier(IdentifierKind.METHOD, "b", "com.example.a")]
    raw = '{"renames":[{"old":"b","new":"sendAuthRequest","confidence":0.9}]}'
    renames = parse_rename_response(raw, ids)
    assert len(renames) == 1
    assert renames[0].new_name == "sendAuthRequest"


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
    (src / "a.java").write_text("package com.example;\npublic class a { void b(){} }", encoding="utf-8")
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


def test_member_sharing_class_name_does_not_corrupt_class(tmp_path):
    # A private field named like its own class must never hijack the class token.
    pkg = tmp_path / "src" / "com" / "example"
    pkg.mkdir(parents=True)
    (pkg / "a.java").write_text("package com.example;\npublic class a { private int a; }", encoding="utf-8")
    renames = [Rename(Identifier(IdentifierKind.FIELD, "a", "com.example.a", private=True), "userId", 0.9)]
    dst = tmp_path / "dst"
    Renamer(0.5).apply(tmp_path / "src", dst, renames)
    out = (dst / "com" / "example" / "a.java").read_text(encoding="utf-8")
    assert "public class a" in out          # class token intact, not corrupted to userId
    assert "userId" not in out              # member left for the AST pass, not mis-renamed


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


def test_mapping_parse():
    m = parse_mapping(SAMPLES.parent / "mapping.txt")
    assert m.original_class("com.example.a") == "com.example.NetworkManager"
    assert m.original_member("com.example.a", "b") == "sendAuthRequest"
    assert m.original_member("com.example.a", "c") == "authToken"
