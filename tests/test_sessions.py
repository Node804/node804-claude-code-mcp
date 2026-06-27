"""Unit tests for session parsing and path safety."""

import json
import tempfile
from pathlib import Path

import pytest

from node804_claude_code_mcp.sessions import (
    _extract_text,
    _list_session_files,
    _read_jsonl,
    _safe_child,
)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")


# ---- _safe_child -----------------------------------------------------------

def test_safe_child_valid(tmp_path):
    result = _safe_child(tmp_path, "subdir", "file.txt")
    assert result == (tmp_path / "subdir" / "file.txt").resolve()


def test_safe_child_traversal_rejected(tmp_path):
    assert _safe_child(tmp_path, "../../etc", "passwd") is None


def test_safe_child_dotdot_rejected(tmp_path):
    assert _safe_child(tmp_path, "..", "secret") is None


def test_safe_child_nested_traversal_rejected(tmp_path):
    assert _safe_child(tmp_path, "ok", "..", "..", "outside") is None


# ---- _extract_text ---------------------------------------------------------

def test_extract_text_string():
    assert _extract_text("hello") == "hello"


def test_extract_text_blocks():
    blocks = [
        {"type": "thinking", "thinking": "..."},
        {"type": "text", "text": "result"},
    ]
    assert _extract_text(blocks) == "result"


def test_extract_text_multiple_text_blocks():
    blocks = [
        {"type": "text", "text": "first"},
        {"type": "text", "text": "second"},
    ]
    assert _extract_text(blocks) == "first\nsecond"


def test_extract_text_empty():
    assert _extract_text(None) == ""
    assert _extract_text([]) == ""


# ---- _read_jsonl -----------------------------------------------------------

def test_read_jsonl_valid(tmp_path):
    f = tmp_path / "session.jsonl"
    write_jsonl(f, [{"type": "user", "timestamp": "2026-01-01T00:00:00Z"}])
    records = _read_jsonl(f)
    assert len(records) == 1
    assert records[0]["type"] == "user"


def test_read_jsonl_skips_malformed(tmp_path):
    f = tmp_path / "session.jsonl"
    f.write_text('{"type":"user"}\nnot json\n{"type":"assistant"}\n', encoding="utf-8")
    records = _read_jsonl(f)
    assert len(records) == 2


def test_read_jsonl_missing_file(tmp_path):
    records = _read_jsonl(tmp_path / "nonexistent.jsonl")
    assert records == []


# ---- _list_session_files ---------------------------------------------------

def test_list_session_files(tmp_path):
    (tmp_path / "abc123.jsonl").write_text("{}", encoding="utf-8")
    (tmp_path / "def456.jsonl").write_text("{}", encoding="utf-8")
    (tmp_path / "not-a-session.txt").write_text("", encoding="utf-8")

    sessions = _list_session_files(tmp_path)
    session_ids = {s["session_id"] for s in sessions}
    assert session_ids == {"abc123", "def456"}


def test_list_session_files_no_file_path_exposed(tmp_path):
    (tmp_path / "abc123.jsonl").write_text("{}", encoding="utf-8")
    sessions = _list_session_files(tmp_path)
    assert "file_path" not in sessions[0]
