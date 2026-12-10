#!/usr/bin/env python3
"""PreToolUse hook (Bash): no background process may outlive the Claude Code session.

Denies:
- `run_in_background` commands that don't go through `.claude/bin/session-bound`, which stops
  the command when Claude Code exits;
- detaching in any command: a trailing or inline `&`, `nohup`, `setsid`, `disown`.

Quoted strings and heredoc bodies are ignored, so `&` inside them is fine. Never fails the
tool call on its own errors: anything unexpected exits 0 silently.
"""

import json
import re
import sys

WRAPPER = ".claude/bin/session-bound"
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
NOT_BACKGROUND = re.compile(r"&&|\d*>&\d*-?|&>>?|\|&")
DETACHERS = re.compile(r"(?<![\w./-])(nohup|setsid|disown)(?![\w-])")


def code_of(command: str) -> str:
    """The command with heredoc bodies and quoted strings blanked out."""
    return QUOTED.sub("''", HEREDOC.sub("", command))


def problem(command: str, background: bool) -> str | None:
    if background and WRAPPER not in command:
        return (
            f"Background commands must run through {WRAPPER} so they stop when the session "
            f"ends, e.g. `{WRAPPER} make dev-admin-api`."
        )
    code = code_of(command)
    if DETACHERS.search(code) or "&" in NOT_BACKGROUND.sub(" ", code):
        return (
            "Detaching a process (&, nohup, setsid, disown) lets it outlive the session. Use "
            f"run_in_background with {WRAPPER} instead."
        )
    return None


def main() -> None:
    event = json.load(sys.stdin)
    if event.get("tool_name") != "Bash":
        return
    tool_input = event.get("tool_input") or {}
    reason = problem(str(tool_input.get("command", "")), bool(tool_input.get("run_in_background")))
    if reason:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                }
            )
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
