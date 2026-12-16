# Findings: what Claude Code (v2.1.287) offers for a multi-session sidebar

Research notes collected while building this project. Verified on
Claude Code 2.1.287, macOS, tmux 3.5a, 2026-12-15.

## Built-in views

| Feature | What it does | Limits |
| --- | --- | --- |
| `claude agents` (agent view) | Full-screen list of all sessions grouped by state; Space peeks, Enter/→ opens, ← returns | Not a persistent sidebar; width not configurable |
| `claude attach <id>` | Opens one background session in this terminal; ← returns to agent view, Ctrl+Z to the shell | Background sessions only |
| `claude agents --json` | Prints active sessions (interactive and background) as JSON; `--all` adds completed ones | ~0.14s per call |
| Agent teams split panes | `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` + `"teammateMode": "tmux"` gives each teammate a pane | For teammates of one session, not a session list |

`claude agents --json` row fields: `pid, id, cwd, kind, startedAt, sessionId, name, status, state`.
- `kind`: `background` or `interactive`. Interactive rows carry no `id`, so they cannot be attached.
- `status`: process activity (`idle`, `busy`).
- `state`: background job outcome (`working`, `done`, ...); absent on interactive rows.

## Mods (plugin function hooks)

A mod is a plugin of TypeScript hooks that can draw UI inside Claude Code
(`Pane`, `AbovePrompt` band, status line, toasts). Authored with the
`plugin-authoring` skill; types are in the skill's `types/claude-code.d.ts`.

Relevant facts for a sidebar:
- `$.ui.open({ id, columns })` opens a `Pane`. It docks beside the transcript
  only in the fullscreen layout and from 110 columns (144 if opened unasked);
  otherwise it sits inline above the prompt. The dock side is the engine's choice.
- `columns` is a request; a width the person drags wins.
- `$.agent.list()` returns this session's subagents and teammates only
  (`id, description, type, status, parentId`).
- `$.session.messages({ agentId })` reads one subagent's transcript.
- Which transcript the main area shows (`view.agentId`) is read-only for a plugin.
- There is no API to list other sessions or to switch the terminal to another session.
- Buttons can trigger engine keybinding actions (`action: "app:..."`), but
  none of the actions found in the binary attaches a given session
  (`agents:switchView`, `agents:togglePin`, `chat:attentionUp/Down`, ...).

Conclusion: an in-app mod can show this session's subagents, but cannot
list or switch between sessions. That is why the session switcher is built
on tmux instead, and the mod is kept for the per-session subagent view.

## Creating sessions

- `claude --bg [--name <name>] "<prompt>"` starts a background session and
  prints `backgrounded · <id> · <name>` (with ANSI colors even when piped).
- In a directory that was never trusted it exits 1 with
  "Workspace not trusted. Run `claude` in <dir> once and accept the trust prompt".
  Observed both with and without a prompt; a previously trusted directory works.
- Without a prompt it prints `backgrounded · <id> · <name> (idle — send a prompt to start)`;
  attaching opens it waiting for the first message.

## Exited sessions

- `claude agents --json --all` also lists exited background sessions; their
  `pid` and `status` are null.
- `claude attach <id>` on an exited session starts it again (it gets a new pid)
  and shows its transcript; `claude stop <id>` returns it to exited.

## tmux switcher verification

- `tmux respawn-pane -k -t <pane> "claude attach <id>"` replaces the viewer in
  the main pane. Killing a viewer this way leaves the background session
  running: verified with a probe session (same pid, still listed afterwards).
- With `mouse on`, curses in the sidebar receives clicks in X10 format
  (`kmous=\E[M` for `tmux-256color`); a simulated click attached the clicked row.
