---
name: finish-session
description: Wrap up a work session by updating TODO.md, the project's Markdown to-do list. Removes implemented features and fixed bugs, and adds new bugs, missing features and verification tasks found during the session. Use when the user says to finish, wrap up or end the session, or asks to update the to-do list.
---

# Finish the session

`TODO.md` (repo root, Markdown) is the single list of open work, grouped under **Bugs**, **Missing features** and **Verification**. Each item is one `- [ ]` checkbox line: a bold short title, then what's wrong or missing, where it is, and how to fix or check it when that's known. Completed items are deleted, not checked off; git history keeps them.

## Steps

1. **Find what changed.** Read the `_Last updated_` line in `TODO.md` for the last recorded commit, then review:
   ```bash
   git log --oneline <last-commit>..HEAD
   git diff --stat <last-commit>..HEAD
   git status --short
   ```
   Also go back over the session itself: what the user asked for, what was built, and what was found but not fixed.
2. **Check the current state.** Run `make lint test`. A failure that is not fixed now becomes a bug entry with the failing command and error.
3. **Remove what's done.** Delete an item only when the code and tests show it is done. Look at the change, a test that covers it, or a live run; the session claiming it is not enough. If an item was partly done, rewrite it so it describes only what remains.
4. **Add what's new.**
   - **Bugs:** defects seen this session and not fixed, including failing live runs, wrong data, warnings that repeat for no reason, and broken commands. Say how to reproduce each one.
   - **Missing features:** things the user asked for that weren't built, and gaps that are now obvious.
   - **Verification:** anything that couldn't be checked here (needs market hours, credentials, a deployment). Browser checks aren't a reason to defer: run them through the Playwright MCP server (`run-dev` skill). Add one here only if the server wasn't available, or if it needs a real desktop browser (fonts, a GPU, a manual look).
   - Don't duplicate an existing item; update it instead. Leave out ideas nobody asked for unless they block something on the list.
5. **Update the header** to `_Last updated: <YYYY-MM-DD> · up to commit `<short HEAD hash>`_`. If there are uncommitted changes, write "uncommitted changes on top of `<hash>`" instead.
6. **Keep other docs consistent.** The README's "Open items" section and `CLAUDE.md` point to `TODO.md` and must not repeat its contents. If the session changed setup, commands or data caveats, update the README and `CLAUDE.md` too.
7. **Stop what you started.** Stop every background task of this session (`TaskStop`) and close the headless browser (`browser_close`). Confirm that nothing listens on the dev ports any more (`lsof -i :8000 -i :8001 -i :5173 -i :5174 -i :7860 -sTCP:LISTEN` prints nothing). No process may outlive the session (rule 7 in `CLAUDE.md`).
8. **Report** to the user: the items removed, the items added, and anything that blocks the next step. Commit `TODO.md` only if the user asks (the pre-commit hooks run on commit; never bypass them).

## Item style

```markdown
- [ ] **Short title.** What is wrong or missing, where it is (`path`, endpoint, table), and the fix or the check when known.
```

Follow the repo's writing rules: concrete, no filler, file paths and commands in backticks.
