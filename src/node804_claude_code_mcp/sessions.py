"""Session and project reading for Claude Code's local JSONL store."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_projects_dir

_MAX_LIMIT = 200


# ---- Path safety -----------------------------------------------------------

def _safe_child(base: Path, *parts: str) -> Path | None:
    """Resolve a path under base, returning None if it escapes the base directory."""
    try:
        candidate = base.joinpath(*parts).resolve()
        base.resolve()  # ensure base itself is resolvable
        candidate.relative_to(base.resolve())  # raises ValueError if outside
        return candidate
    except (ValueError, OSError):
        return None


# ---- Project listing -------------------------------------------------------

def list_projects() -> list[dict[str, Any]]:
    """List all projects in ~/.claude/projects/, sorted by most recent activity."""
    projects_dir = get_projects_dir()
    if not projects_dir.is_dir():
        return []

    results = []
    for entry in projects_dir.iterdir():
        if not entry.is_dir():
            continue
        sessions = _list_session_files(entry)
        timestamps = sorted(
            (s["last_activity"] for s in sessions if s["last_activity"]),
            reverse=True,
        )
        results.append(
            {
                "slug": entry.name,
                "session_count": len(sessions),
                "last_activity": timestamps[0] if timestamps else None,
            }
        )

    results.sort(key=lambda p: p["last_activity"] or "", reverse=True)
    return results


# ---- Session file listing --------------------------------------------------

def _list_session_files(project_dir: Path) -> list[dict[str, Any]]:
    sessions = []
    for f in project_dir.glob("*.jsonl"):
        stat = f.stat()
        sessions.append(
            {
                "session_id": f.stem,
                "project_slug": project_dir.name,
                "last_activity": _mtime_iso(stat),
                "size_bytes": stat.st_size,
            }
        )
    sessions.sort(key=lambda s: s["last_activity"] or "", reverse=True)
    return sessions


def list_sessions(project_slug: str | None = None, limit: int = 20) -> dict[str, Any]:
    limit = min(limit, _MAX_LIMIT)
    projects_dir = get_projects_dir()
    sessions: list[dict[str, Any]] = []

    if project_slug:
        project_dir = _safe_child(projects_dir, project_slug)
        if not project_dir or not project_dir.is_dir():
            return {"error": f"Project not found: {project_slug}"}
        sessions = _list_session_files(project_dir)
    else:
        if not projects_dir.is_dir():
            return {"total": 0, "shown": 0, "sessions": []}
        for entry in projects_dir.iterdir():
            if entry.is_dir():
                sessions.extend(_list_session_files(entry))
        sessions.sort(key=lambda s: s["last_activity"] or "", reverse=True)

    return {
        "total": len(sessions),
        "shown": min(len(sessions), limit),
        "sessions": sessions[:limit],
    }


# ---- JSONL reading ---------------------------------------------------------

def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    except OSError:
        pass
    return records


def _extract_text(content: str | list[dict] | None) -> str:
    if not content:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(
        b.get("text", "") for b in content if b.get("type") == "text"
    ).strip()


def _extract_tool_calls(content: list[dict]) -> list[str]:
    return [b["name"] for b in content if b.get("type") == "tool_use" and b.get("name")]


# ---- Public session API ----------------------------------------------------

def get_session(
    session_id: str,
    project_slug: str,
    include_thinking: bool = False,
) -> dict[str, Any]:
    projects_dir = get_projects_dir()
    path = _safe_child(projects_dir, project_slug, f"{session_id}.jsonl")
    if not path or not path.is_file():
        return {"error": f"Session not found: {session_id}"}

    messages = []
    for rec in _read_jsonl(path):
        rtype = rec.get("type")

        if rtype == "user":
            text = _extract_text(rec.get("message", {}).get("content"))
            if not text:
                continue
            messages.append(
                {
                    "uuid": rec.get("uuid"),
                    "role": "user",
                    "timestamp": rec.get("timestamp"),
                    "text": text,
                }
            )

        elif rtype == "assistant":
            msg = rec.get("message", {})
            content = msg.get("content") or []

            text_parts = [b.get("text", "") for b in content if b.get("type") == "text"]
            text = "\n".join(text_parts).strip()

            if include_thinking:
                thinking_parts = [
                    f"<thinking>\n{b['thinking']}\n</thinking>"
                    for b in content
                    if b.get("type") == "thinking" and b.get("thinking")
                ]
                if thinking_parts:
                    text = "\n".join(thinking_parts) + ("\n\n" + text if text else "")

            tool_calls = _extract_tool_calls(content)
            if not text and not tool_calls:
                continue

            messages.append(
                {
                    "uuid": rec.get("uuid"),
                    "role": "assistant",
                    "timestamp": rec.get("timestamp"),
                    "text": text,
                    "model": msg.get("model"),
                    "tool_calls": tool_calls or None,
                }
            )

    return {
        "session_id": session_id,
        "project_slug": project_slug,
        "message_count": len(messages),
        "messages": messages,
    }


def get_session_stats(session_id: str, project_slug: str) -> dict[str, Any]:
    projects_dir = get_projects_dir()
    path = _safe_child(projects_dir, project_slug, f"{session_id}.jsonl")
    if not path or not path.is_file():
        return {"error": f"Session not found: {session_id}"}

    user_count = 0
    assistant_count = 0
    total_input = 0
    total_output = 0
    cache_read = 0
    first_ts = None
    last_ts = None
    models: set[str] = set()
    cwd = None

    for rec in _read_jsonl(path):
        rtype = rec.get("type")
        if rtype not in ("user", "assistant"):
            continue

        ts = rec.get("timestamp")
        if ts:
            if not first_ts or ts < first_ts:
                first_ts = ts
            if not last_ts or ts > last_ts:
                last_ts = ts

        if rtype == "user":
            user_count += 1
            if not cwd:
                cwd = rec.get("cwd")
        elif rtype == "assistant":
            assistant_count += 1
            msg = rec.get("message", {})
            if msg.get("model"):
                models.add(msg["model"])
            usage = msg.get("usage") or {}
            total_input += usage.get("input_tokens", 0)
            total_output += usage.get("output_tokens", 0)
            cache_read += usage.get("cache_read_input_tokens", 0)

    duration_minutes = None
    if first_ts and last_ts and first_ts != last_ts:
        fmt = "%Y-%m-%dT%H:%M:%S.%fZ"
        try:
            t0 = datetime.strptime(first_ts[:26] + "Z", fmt).replace(tzinfo=timezone.utc)
            t1 = datetime.strptime(last_ts[:26] + "Z", fmt).replace(tzinfo=timezone.utc)
            duration_minutes = round((t1 - t0).total_seconds() / 60)
        except ValueError:
            pass

    return {
        "session_id": session_id,
        "project_slug": project_slug,
        "message_count": user_count + assistant_count,
        "user_messages": user_count,
        "assistant_messages": assistant_count,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "cache_read_tokens": cache_read,
        "first_message": first_ts,
        "last_message": last_ts,
        "duration_minutes": duration_minutes,
        "models_used": sorted(models),
        "cwd": cwd,
    }


def search_sessions(
    query: str,
    project_slug: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    limit = min(limit, _MAX_LIMIT)
    projects_dir = get_projects_dir()
    lower = query.lower()
    hits: list[dict[str, Any]] = []

    if project_slug:
        project_dir = _safe_child(projects_dir, project_slug)
        if not project_dir or not project_dir.is_dir():
            return {"error": f"Project not found: {project_slug}"}
        slugs = [project_slug]
    else:
        if not projects_dir.is_dir():
            return {"query": query, "total": 0, "shown": 0, "hits": []}
        slugs = [e.name for e in projects_dir.iterdir() if e.is_dir()]

    for slug in slugs:
        if len(hits) >= limit:
            break
        slug_dir = _safe_child(projects_dir, slug)
        if not slug_dir:
            continue
        for session in _list_session_files(slug_dir):
            if len(hits) >= limit:
                break
            path = slug_dir / f"{session['session_id']}.jsonl"
            for rec in _read_jsonl(path):
                rtype = rec.get("type")
                if rtype not in ("user", "assistant"):
                    continue

                full_text = _extract_text(rec.get("message", {}).get("content") or [])
                uuid = rec.get("uuid", "")

                idx = full_text.lower().find(lower)
                if idx == -1:
                    continue

                ctx = 200
                start = max(0, idx - ctx)
                end = min(len(full_text), idx + len(query) + ctx)
                snippet = full_text[start:end].strip()
                if start > 0:
                    snippet = "…" + snippet
                if end < len(full_text):
                    snippet = snippet + "…"

                hits.append(
                    {
                        "session_id": session["session_id"],
                        "project_slug": slug,
                        "message_uuid": uuid,
                        "role": rtype,
                        "timestamp": rec.get("timestamp"),
                        "snippet": snippet,
                    }
                )

    return {
        "query": query,
        "total": len(hits),
        "shown": min(len(hits), limit),
        "hits": hits[:limit],
    }


# ---- Helpers ---------------------------------------------------------------

def _mtime_iso(stat: Any) -> str:
    return datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
