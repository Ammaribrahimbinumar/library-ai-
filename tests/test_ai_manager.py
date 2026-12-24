from __future__ import annotations

import platform
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from libraryai import ai_manager


def test_version_tuple_handles_versions():
    assert ai_manager._version_tuple("0.7.0") == (0, 7, 0)
    assert ai_manager._version_tuple("v0.40.25") == (0, 40, 25)
    assert ai_manager._version_tuple("unknown") == (0,)


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("win32", "AMD64", ("ollama-windows-amd64.zip", "zip")),
        ("win32", "ARM64", ("ollama-windows-arm64.zip", "zip")),
        ("darwin", "x86_64", ("ollama-darwin.tgz", "tgz")),
        ("linux", "x86_64", ("ollama-linux-amd64.tar.zst", "zst")),
        ("linux", "aarch64", ("ollama-linux-arm64.tar.zst", "zst")),
    ],
)
def test_platform_asset_selection(monkeypatch, system, machine, expected):
    monkeypatch.setattr(ai_manager.sys, "platform", system)
    monkeypatch.setattr(ai_manager.platform, "machine", lambda: machine)
    assert ai_manager._platform_asset() == expected


def test_safe_target_rejects_parent_traversal(tmp_path):
    with pytest.raises(RuntimeError):
        ai_manager._safe_target(tmp_path, "../outside.txt")
    with pytest.raises(RuntimeError):
        ai_manager._safe_target(tmp_path, "folder/../../outside.txt")


def test_safe_target_accepts_nested_file(tmp_path):
    result = ai_manager._safe_target(tmp_path, "bin/ollama")
    assert result == (tmp_path / "bin" / "ollama").resolve()


def test_zip_runtime_extraction(tmp_path):
    archive = tmp_path / "runtime.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("bin/ollama.exe", "binary")
        zf.writestr("lib/ollama/test.dll", "library")
    destination = tmp_path / "runtime"
    ai_manager._extract_archive(archive, "zip", destination)
    assert (destination / "bin" / "ollama.exe").read_text() == "binary"
    assert (destination / "lib" / "ollama" / "test.dll").read_text() == "library"


def test_tgz_runtime_extraction(tmp_path):
    source = tmp_path / "ollama"
    source.write_text("binary")
    archive = tmp_path / "runtime.tgz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(source, arcname="bin/ollama")
    destination = tmp_path / "runtime"
    ai_manager._extract_archive(archive, "tgz", destination)
    assert (destination / "bin" / "ollama").read_text() == "binary"


def test_ai_plan_filters_unknown_paths_and_asks_questions(monkeypatch):
    from libraryai import library_assistant

    candidate = str(Path.home().resolve())
    monkeypatch.setattr(library_assistant, "discover_candidates", lambda: [
        {"path": candidate, "name": "home", "drive": "/", "kind": "folder"}
    ])
    monkeypatch.setattr(library_assistant, "default_model", lambda: "test-model")

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"response": json.dumps({
                "message": "Which library belongs to your family?",
                "questions": ["Who owns this folder?"],
                "selections": [{"path": candidate, "collection_name": "Family"},
                               {"path": "/not-a-real-path", "collection_name": "Fake"}]
            })}).encode()

    import json
    monkeypatch.setattr(library_assistant.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())
    result = library_assistant.make_plan("Organise my drives")
    assert result["questions"] == ["Who owns this folder?"]
    assert result["selections"] == []


def test_ai_plan_only_returns_discovered_paths(monkeypatch):
    from libraryai import library_assistant
    candidate = str(Path.home().resolve())
    monkeypatch.setattr(library_assistant, "discover_candidates", lambda: [
        {"path": candidate, "name": "home", "drive": "/", "kind": "folder"}
    ])
    monkeypatch.setattr(library_assistant, "default_model", lambda: "test-model")

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"response": json.dumps({
                "message": "Here is your plan.",
                "questions": [],
                "selections": [
                    {"path": candidate, "collection_name": "Personal", "label": "My files"},
                    {"path": "/not-a-real-path", "collection_name": "Fake"}
                ]
            })}).encode()

    import json
    monkeypatch.setattr(library_assistant.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())
    result = library_assistant.make_plan("Organise my personal files")
    assert len(result["selections"]) == 1
    assert result["selections"][0]["path"] == candidate


def test_ai_plan_drops_overlapping_folders(monkeypatch):
    from libraryai import library_assistant
    parent = Path.home().resolve()
    child = parent / "Documents"
    monkeypatch.setattr(library_assistant, "discover_candidates", lambda: [
        {"path": str(parent), "name": "home", "drive": "/", "kind": "folder"},
        {"path": str(child), "name": "Documents", "drive": "/", "kind": "folder"}
    ])
    monkeypatch.setattr(library_assistant, "default_model", lambda: "test-model")

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"response": json.dumps({
                "message": "Plan ready.", "questions": [],
                "selections": [
                    {"path": str(parent), "collection_name": "Personal"},
                    {"path": str(child), "collection_name": "Study"}
                ]
            })}).encode()

    import json
    monkeypatch.setattr(library_assistant.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse())
    result = library_assistant.make_plan("Organise study files")
    assert [x["path"] for x in result["selections"]] == [str(child)]
