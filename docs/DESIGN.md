# Session switcher: design (v0.1)

## Goal

Focus on a handful of Claude Code sessions at once: a persistent list of the
sessions the person chose to watch in a narrow right column (28 columns by default), and the selected
session open and usable on the left. Clicking a session in the list
switches the left side to it. Sessions started from the sidebar are watched
automatically; any session can be unwatched without stopping it.

## Layout

```
+-- main pane ----------------------------+-- sidebar (28 columns) ---+
| claude attach <selected id>             | WATCHING 3 · 1 working     |
|                                         |                            |
| (the full interactive session;          | + new session              |
|  starts on `claude agents` until a      | + add existing             |
|  session is picked)                     |                            |
|                                         | ● api refactor             |
|                                         |   working · backend        |
|                                         | ▸ paper draft              |
|                                         |   idle · thesis            |
|                                         | ✓ bug triage               |
|                                         |   done · exited · backend  |
|                                         | ⏎ open n new a add x ...   |
+-----------------------------------------+----------------------------+
```

## Components

- `bin/claude-sessions` (bash): creates or reattaches the tmux session
  `claude-sessions`; main pane runs `claude agents`, sidebar pane runs
  `session_list.py --target <main pane id>`; turns tmux mouse mode on.
- `bin/session_list.py` (python, stdlib curses):
  - every 2s runs `claude agents --json --all` (exited sessions included);
  - two views:
    - watched (default): only ids in `~/.config/claude-session-sidebar/watched.json`,
      sorted needs input, working, failed, idle, done, newest first within a
      group; ids no longer listed by the CLI show as `missing`; `x` unwatches;
    - adding (`a` or `+ add existing`): every unwatched background session,
      newest first; Enter/click watches it; `esc` or `← back` returns;
  - two rows per session: `glyph name`, then `state[ · exited] · cwd basename`;
  - the watch file is written via temp file + rename;
  - `+ new session` row (click) or `n`: asks first message (required), name
    (optional) and directory (default: cwd of the session open on the left),
    runs `claude --bg [--name N] "<message>"` there, watches and attaches the new id;
    a failure (e.g. untrusted workspace) stays shown until the next attempt;
  - Enter or click: `tmux respawn-pane -k -t <main> "claude attach <id>"`,
    then focus the main pane; `▸` marks the attached session.

## Glyphs and colors

`●` working (green), `?` needs input (yellow), `✗` failed (yellow),
`○` idle, `✓` done, `▸` currently open on the left.

## Known limits / next iterations

1. Interactive (non-background) sessions cannot be opened from the list.
2. `←` inside the main pane returns to the built-in agent view, which duplicates the list.
3. No per-session preview (last message) in the sidebar yet; `claude logs <id>` could feed it.
4. No actions on rows yet (stop, rename, new session).
5. Sidebar width is a tmux pane; drag the border with the mouse to resize.
