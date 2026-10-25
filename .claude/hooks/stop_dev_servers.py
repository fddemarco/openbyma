#!/usr/bin/env python3
"""Stop hook: stop the dev servers this Claude session started when it finishes a turn.

Matches the API (uvicorn), the Vite dev server and the trackio dashboard, and only processes
whose environment carries this session's CLAUDE_CODE_SESSION_ID, so a `make dev` running in
the user's own terminal is left alone. Restarting them takes seconds (`run-dev` skill).

Linux only (reads /proc). Never blocks: any failure exits 0 silently.
"""

import json
import os
import re
import signal
import sys
from pathlib import Path

SERVERS = (
    re.compile(r"uvicorn\s+app\.main:app"),
    re.compile(r"/vite/bin/vite\.js"),
    re.compile(r"\btrackio\s+show\b"),
)


def session_of(process: Path) -> str | None:
    for variable in (process / "environ").read_bytes().split(b"\0"):
        if variable.startswith(b"CLAUDE_CODE_SESSION_ID="):
            return variable.split(b"=", 1)[1].decode()
    return None


def command_of(process: Path) -> str:
    return (process / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")


def main() -> None:
    session = json.load(sys.stdin).get("session_id")
    if not session or not Path("/proc").is_dir():
        return
    for process in Path("/proc").iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid():
            continue
        try:
            if session_of(process) != session:
                continue
            if any(pattern.search(command_of(process)) for pattern in SERVERS):
                os.kill(int(process.name), signal.SIGTERM)
        except (OSError, ValueError):
            continue


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
