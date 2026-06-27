"""Claude Code MCP server entry point."""

import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import __version__
from .config import get_projects_dir
from .sessions import (
    get_session,
    get_session_stats,
    list_projects,
    list_sessions,
    search_sessions,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

mcp = FastMCP("node804_claude_code_mcp")


@mcp.tool()
async def server_status() -> dict[str, Any]:
    """Show the current server configuration.

    Returns the version, the resolved Claude Code data directory, and the
    number of projects found.
    """
    projects = list_projects()
    return {
        "version": __version__,
        "claude_dir": str(get_projects_dir().parent),
        "projects_dir": str(get_projects_dir()),
        "project_count": len(projects),
    }


@mcp.tool()
async def list_claude_projects() -> dict[str, Any]:
    """List all Claude Code projects in the local session store.

    Reads from ``~/.claude/projects/`` (or ``CLAUDE_DIR`` if set).
    Returns each project's slug, session count, and last activity timestamp,
    sorted most-recent first.
    """
    return {
        "projects_dir": str(get_projects_dir()),
        "projects": list_projects(),
    }


@mcp.tool()
async def list_claude_sessions(
    project_slug: str = "",
    limit: int = 20,
) -> dict[str, Any]:
    """List Claude Code sessions, optionally filtered to a single project.

    Args:
        project_slug: The project slug (as returned by list_claude_projects).
                      Leave empty to list sessions across all projects.
        limit: Maximum number of sessions to return. Defaults to 20.
    """
    return list_sessions(project_slug or None, limit=limit)


@mcp.tool()
async def get_claude_session(
    session_id: str,
    project_slug: str,
    include_thinking: bool = False,
) -> dict[str, Any]:
    """Get the full conversation transcript from a Claude Code session.

    Returns user and assistant messages in order, with timestamps and tool
    call names. Internal thinking blocks are excluded unless include_thinking
    is set.

    Args:
        session_id: The session UUID (as returned by list_claude_sessions).
        project_slug: The project the session belongs to.
        include_thinking: Include assistant thinking blocks. Defaults to False.
    """
    return get_session(session_id, project_slug, include_thinking=include_thinking)


@mcp.tool()
async def get_claude_session_stats(
    session_id: str,
    project_slug: str,
) -> dict[str, Any]:
    """Get token usage, timing, and message counts for a Claude Code session.

    Returns input/output token totals, cache read tokens, duration in
    minutes, models used, and the working directory the session was run from.

    Args:
        session_id: The session UUID.
        project_slug: The project the session belongs to.
    """
    return get_session_stats(session_id, project_slug)


@mcp.tool()
async def search_claude_sessions(
    query: str,
    project_slug: str = "",
    limit: int = 20,
) -> dict[str, Any]:
    """Search for text across Claude Code session messages.

    Case-insensitive full-text search over all user and assistant messages.
    Returns matching snippets with surrounding context, session IDs, and
    timestamps.

    Args:
        query: Text to search for.
        project_slug: Limit search to a single project. Leave empty to
                      search all projects.
        limit: Maximum number of hits to return. Defaults to 20.
    """
    return search_sessions(query, project_slug or None, limit=limit)


def main() -> None:
    logger.info(f"node804-claude-code-mcp v{__version__} starting")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
