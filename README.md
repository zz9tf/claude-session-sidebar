# claude-session-sidebar

A tmux layout for running several Claude Code sessions at once: the open
session on the left, a live list of the sessions you chose to watch on the
right. Click a session (or select it and press Enter) to switch the left side to it.

```
+-- open session -----------------------+-- sessions (28 col) +
| claude attach <id>                    | ● api refactor      |
|                                       | ▸ paper draft       |
|                                       | ✓ bug triage        |
+---------------------------------------+---------------------+
```

## Requirements

- macOS or Linux (on Windows: inside WSL)
- Claude Code with `claude agents --json` / `claude attach`, logged in (tested on 2.1.287 and 2.1.347)
- tmux 2.1+ (tested on 3.4 and 3.5a)
- python3 3.7+ with curses (standard library only)

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/zz9tf/claude-session-sidebar/main/install.sh | bash
```

or, from a clone of this repository, `./install.sh`. The installer checks the
requirements, links `~/.local/bin/tmclaude` to `bin/tmclaude` (cloning the
repository into `~/.local/share/claude-session-sidebar` when piped from curl),
and adds `~/.local/bin` to your shell's PATH if it is missing. Running it again
updates the clone. `./install.sh --uninstall` removes the command.

**Windows:** tmux and curses do not exist natively. Install WSL
(`wsl --install` in an admin PowerShell, then reboot), install and log in to
Claude Code inside the Linux distribution, and run the installer there.

## Usage

```bash
tmclaude
```

| In the sidebar | Action |
| --- | --- |
| click a session / `⏎` | open it on the left (focus moves there) |
| `n` | start a new background session, watch it and open it (see below) |
| `a` | pick sessions to watch from all background sessions (blocked first, exited last) |
| `x` | unwatch the selected session (it keeps running; only hidden here) |
| `s` | stop the selected session after a `y/n` confirmation, and unwatch it (its transcript stays; `a` can watch and reopen it) |
| `r` | rename the selected running session (sent to it as `/rename`) |
| `w` | open the selected session in its own tmux session `cw-<id>`, to view from another terminal |
| `l` | list the open `cw-<id>` sessions with their `tmux attach -t cw-<id>` commands |
| `q` | close the selected session's `cw-<id>` (on the list or in `l`); the session keeps running |
| `h` | show every key and status icon |
| `Q` | close the whole layout (sessions, `cw-<id>` windows and the watch list stay; `tmclaude` builds a new one) |
| `esc` / click `← back` | leave `a`, `l` or `h` (pressing the same key again also does) |
| `↑` `↓` / `j` `k` / mouse wheel | move the cursor; a list longer than the pane scrolls with it |

The list refreshes every 2 seconds on its own.

Moving between panes: click a pane, or `Ctrl+b` then `←`/`→`.
Leave the whole layout: `Ctrl+b d` (sessions keep running); re-run
`tmclaude` to come back. Settings via environment variables:
`CLAUDE_SESSIONS_SIDEBAR_COLUMNS` (default 28) and
`CLAUDE_SESSIONS_TMUX_NAME` (default `claude-sessions`).

### The watch list

The sidebar shows only watched sessions. The list lives in
`~/.config/claude-session-sidebar/watched.json` (override with
`CLAUDE_SESSIONS_WATCH_FILE`) and survives restarts. Sessions that have
exited stay listed as `exited`; opening one starts it again. A watched
session deleted with `claude rm` stays listed dimmed until you unwatch it.

### Starting a new session (new topic)

Press `n` in the sidebar and type a name (optional: `⏎` skips it, `esc`
cancels). It runs `claude --bg [--name <name>]` in the directory of the
session open on the left and opens the new, idle session there, where you
type its first message.
If that session is in a Claude worktree (`.claude/worktrees/`), the new one
starts in the main repo instead.
If the directory has never been trusted,
Claude Code refuses ("Workspace not trusted"); the sidebar shows that
message. Fix it by running `claude` once in that directory and accepting the
trust prompt.

Only background sessions (started with `claude --bg` or from agent view)
can be watched; plain interactive sessions have no id to attach.

### If the sidebar crashes

The sidebar pane stays open, shows the error and restarts the sidebar after
5 seconds (`CLAUDE_SESSIONS_RESTART_SECONDS`); Enter restarts it at once.
Every crash is appended to `~/.config/claude-session-sidebar/sidebar.log`.
To debug clicks, start it with `CLAUDE_SESSIONS_DEBUG_MOUSE=1 tmclaude` (after
closing the layout): every mouse event is logged there too.

## Repository layout

| Path | What |
| --- | --- |
| `bin/tmclaude` | launcher: builds or reattaches the tmux layout |
| `install.sh` | installer for the `tmclaude` command |
| `bin/session_list.py` | the sidebar (curses) |
| `bin/run-sidebar` | runs the sidebar; on a crash logs it, shows it and restarts it after 5s |
| `tests/` | unit tests for the sidebar (`python -m unittest discover -s tests`) |
| `docs/DESIGN.md` | design of the session switcher |
| `docs/findings.md` | what Claude Code offers and why tmux was chosen |
| `mod/agent-sidebar/` | Claude Code mod: in-app pane listing the current session's subagents |
| `docs/agent-sidebar-mod-design.md` | design of that mod |

## The in-app mod (`mod/agent-sidebar`)

A Claude Code plugin that docks a pane listing the subagents of the current
session with their status; selecting one shows its latest messages. Load it with:

```bash
claude --plugin-dir ./mod/agent-sidebar
```

Checks: `claude plugin validate mod/agent-sidebar` and `claude plugin test mod/agent-sidebar`.

## License

MIT; see [LICENSE](LICENSE).
