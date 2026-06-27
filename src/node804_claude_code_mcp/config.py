"""Configuration for the Claude Code MCP server."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def get_claude_dir() -> Path:
    override = os.getenv("CLAUDE_DIR")
    if override:
        return Path(override)
    return Path.home() / ".claude"


def get_projects_dir() -> Path:
    return get_claude_dir() / "projects"
