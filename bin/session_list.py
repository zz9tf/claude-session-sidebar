#!/usr/bin/env python3
"""Sidebar of watched Claude Code sessions; picking one attaches it in the main tmux pane."""

import argparse
import curses
import json
import os
import pathlib
import re
import subprocess
import time
import unicodedata

REFRESH_SECONDS = 2.0
ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOG_FILE = pathlib.Path("~/.config/claude-session-sidebar/sidebar.log").expanduser()
WATCH_FILE = pathlib.Path(
    os.environ.get("CLAUDE_SESSIONS_WATCH_FILE", "~/.config/claude-session-sidebar/watched.json")
).expanduser()

# `status` is the process's activity, `state` the job's outcome; state wins when present.
GLYPHS = {
    "working": "●",
    "busy": "●",
    "needs_input": "?",
    "waiting": "?",
    "done": "✓",
    "failed": "✗",
    "idle": "○",
    "missing": "·",
}
# Lower sorts first: sessions that need the person float to the top.
RANK = {"needs_input": 0, "waiting": 0, "working": 1, "busy": 1, "failed": 2, "idle": 3, "done": 4}

# Python exposes BUTTON5_PRESSED only from 3.10 on; the value is ncurses' own.
WHEEL_UP = curses.BUTTON4_PRESSED
WHEEL_DOWN = getattr(curses, "BUTTON5_PRESSED", 0x200000)

WATCHED, ADDING, MONITORS, HELP = "watched", "adding", "monitors", "help"

# Short enough that each "key meaning" pair fits one row of the 28-column sidebar.
HELP_KEYS = [
    ("⏎/click", "open on the left"),
    ("n", "new (auto-watched)"),
    ("a", "add existing"),
    ("x", "unwatch, no stop"),
    ("s", "stop+unwatch (y/n)"),
    ("r", "rename running one"),
    ("w", "open in own tmux"),
    ("l", "list own tmux"),
    ("q", "close own tmux"),
    ("h", "this help"),
    ("Q", "close the layout"),
    ("↑↓ wheel", "move / scroll"),
    ("esc", "back"),
]
HELP_GLYPHS = [
    ("●", "working"),
    ("?", "needs your input"),
    ("✗", "failed"),
    ("○", "idle"),
    ("✓", "done; + exited = stopped"),
    ("·", "blocked / missing"),
    ("▸", "open on the left"),
]


def fetch_sessions():
    """
    Only background sessions carry an `id` that `claude attach` accepts.
    `--all` keeps exited ones, so a watched session that finished still shows;
    attaching an exited session starts it again.
    """
    out = subprocess.run(
        ["claude", "agents", "--json", "--all"], capture_output=True, text=True, check=True
    ).stdout
    sessions = {}
    for s in json.loads(out):
        if "id" in s:
            # Exited sessions report `pid`/`status` as null or leave them out.
            s["phase"] = s.get("state") or s.get("status") or "exited"
            s["isRunning"] = s.get("pid") is not None
            sessions[s["id"]] = s
    return sessions


def rank(session):
    return (RANK.get(session["phase"], 5), -session["startedAt"])


def watched_rows(sessions, watched):
    """A watched id the CLI no longer lists (removed with `claude rm`) stays visible so it can be unwatched."""
    rows = [
        sessions.get(i) or {"id": i, "name": i, "phase": "missing", "cwd": "", "startedAt": 0, "isRunning": False}
        for i in watched
    ]
    return sorted(rows, key=rank)


def add_rank(session):
    """Blocked (waiting for a first prompt) first, other live sessions next, exited last."""
    if session["phase"] == "blocked":
        return 0
    return 1 if session["isRunning"] else 2


def addable_rows(sessions, watched):
    return sorted(
        (s for s in sessions.values() if s["id"] not in watched),
        key=lambda s: (add_rank(s), -s["startedAt"]),
    )


def log(message):
    """stderr belongs to the curses screen while it runs, so notes go to the log file."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a") as out:
        out.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")


def load_watched(path=WATCH_FILE):
    if not path.exists():
        return []
    return list(json.loads(path.read_text())["watched"])


def save_watched(ids, path=WATCH_FILE):
    """Write-then-rename so a crash never leaves a half-written list."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"watched": ids}, indent=2) + "\n")
    tmp.replace(path)


def cell_width(char):
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def clip(text, width):
    """
    Rows must stay on one line or the click-to-row mapping breaks; widths are
    terminal cells, so CJK session names count double.
    """
    indent = text[: len(text) - len(text.lstrip(" "))]
    text = indent + " ".join(text.split())
    if sum(map(cell_width, text)) <= width:
        return text
    out, used = "", 0
    for char in text:
        if used + cell_width(char) > width - 1:
            break
        out += char
        used += cell_width(char)
    return out + "…"


def wrap(text, width, indent, first=""):
    """
    Splits into terminal rows of at most `width` cells: the first led by
    `first`, the rest by `indent`. Breaks at a space when one fits; CJK runs
    and words longer than a row break anywhere.
    """
    text = " ".join(text.split())
    rows, prefix = [], first
    while True:
        room = width - sum(map(cell_width, prefix))
        if sum(map(cell_width, text)) <= room:
            rows.append(prefix + text)
            return rows
        cut, used = 0, 0
        for i, char in enumerate(text):
            if used + cell_width(char) > room:
                break
            used += cell_width(char)
            cut = i + 1
        space = text.rfind(" ", 0, cut + 1)
        if space > 0:
            cut = space
        cut = max(cut, 1)
        rows.append(prefix + text[:cut].rstrip())
        text = text[cut:].lstrip()
        # A pane narrower than the indent leaves no room, so the fit check
        # above never passes; without this the empty remainder loops forever.
        if not text:
            return rows
        prefix = indent


def attach(target_pane, session_id):
    """
    `respawn-pane -k` ends only the viewer in the main pane; the background
    session itself keeps running (see docs/findings.md).
    """
    subprocess.run(
        ["tmux", "respawn-pane", "-k", "-t", target_pane, f"claude attach {session_id}"],
        check=True,
    )
    subprocess.run(["tmux", "select-pane", "-t", target_pane], check=True)


def show_agent_view(target_pane):
    """Puts the main pane back on the built-in agent list, its starting screen."""
    subprocess.run(["tmux", "respawn-pane", "-k", "-t", target_pane, "claude agents"], check=True)


def main_repo_dir(path):
    """
    New sessions never start in a Claude worktree: its path maps to the repo
    that holds it. If that is gone too, the nearest parent left is used.
    """
    repo = pathlib.Path(path.split("/.claude/worktrees/")[0])
    return str(next(p for p in (repo, *repo.parents) if p.is_dir()))


def create_session(name, cwd):
    """
    Started without a prompt, the session waits idle for the first message,
    typed in it once it opens. An untrusted directory makes `claude --bg`
    refuse. Returns the new session's id; raises with the CLI's own message.
    """
    argv = ["claude", "--bg", *(["--name", name] if name else [])]
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    output = ANSI.sub("", done.stdout + done.stderr)
    match = re.search(r"backgrounded · (\S+)", output)
    if done.returncode != 0 or match is None:
        raise RuntimeError(output.strip().splitlines()[0] if output.strip() else f"claude exited {done.returncode}")
    return match.group(1)


def pack(items, width):
    """Footer rows: items joined by two spaces, never split across rows."""
    rows = []
    for item in items:
        joined = f"{rows[-1]}  {item}" if rows else item
        if rows and sum(map(cell_width, joined)) <= width:
            rows[-1] = joined
        else:
            rows.append(item)
    return rows


def wait_until(check, seconds, what):
    """Polls `check` every 0.25s; raises naming `what` if it never holds."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.25)
    raise RuntimeError(f"timed out waiting for {what}")


def rename_session(session_id, name):
    """
    The CLI has no rename command, so this types `/rename <name>` into a
    throwaway viewer of the session (a hidden tmux session), confirms the new
    name through `claude agents`, and closes the viewer. The session itself,
    and whatever the main pane shows, are untouched.
    """
    viewer = f"claude-sessions-rename-{session_id}"
    pane = subprocess.run(
        ["tmux", "new-session", "-d", "-s", viewer, "-x", "120", "-y", "30",
         "-P", "-F", "#{pane_id}", f"claude attach {session_id}"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    try:
        def prompt_ready():
            screen = subprocess.run(
                ["tmux", "capture-pane", "-p", "-t", pane], capture_output=True, text=True, check=True
            ).stdout
            return "❯" in screen

        wait_until(prompt_ready, 15, "the session's prompt")
        subprocess.run(["tmux", "send-keys", "-t", pane, "-l", f"/rename {name}"], check=True)
        time.sleep(0.3)
        subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"], check=True)
        wait_until(lambda: fetch_sessions().get(session_id, {}).get("name") == name, 10, "the new name")
    finally:
        subprocess.run(["tmux", "kill-session", "-t", viewer], check=True)


# Short so `tmux attach -t cw-<id>` fits one 28-column sidebar row.
WATCH_PREFIX = "cw-"


def watch_name(session_id):
    """The tmux session a watch window lives in; attach to it from any terminal."""
    return f"{WATCH_PREFIX}{session_id}"


def open_watch_ids():
    out = subprocess.run(
        ["tmux", "list-sessions", "-F", "#{session_name}"], capture_output=True, text=True, check=True
    ).stdout
    return {name[len(WATCH_PREFIX):] for name in out.split() if name.startswith(WATCH_PREFIX)}


def open_watch(session_id):
    """A separate tmux session showing the session, for a second terminal to attach to."""
    subprocess.run(
        ["tmux", "new-session", "-d", "-s", watch_name(session_id), f"claude attach {session_id}"],
        check=True,
    )


def close_watch(session_id):
    """Ends only the viewer; the session keeps running."""
    subprocess.run(["tmux", "kill-session", "-t", watch_name(session_id)], check=True)


def close_layout(target_pane):
    """
    Kills the tmux session holding the layout (found through the main pane).
    Background sessions, cw-<id> windows and the watch list are untouched;
    tmclaude builds a fresh layout next time.
    """
    subprocess.run(["tmux", "kill-session", "-t", target_pane], check=True)


def stop_session(session_id):
    """Ends the session's process; its transcript stays, so attaching restarts it."""
    done = subprocess.run(["claude", "stop", session_id], capture_output=True, text=True)
    if done.returncode != 0:
        output = ANSI.sub("", done.stdout + done.stderr).strip()
        raise RuntimeError(output.splitlines()[0] if output else f"claude stop exited {done.returncode}")


def scroll_top(top, first, last, size, total):
    """
    The first visible line of a `size`-line window over `total` lines, moved
    from `top` only as far as needed to show lines first..last; an item taller
    than the window shows its start.
    """
    top = max(top, last - size + 1)
    top = min(top, first)
    return max(0, min(top, total - size))


class SessionList:
    def __init__(self, screen, target_pane):
        self.screen = screen
        self.target = target_pane
        self.sessions = {}
        self.watched = load_watched()
        self.mode = WATCHED
        self.cursor = 0
        # First visible line of the scrolling part, below the fixed header.
        self.top = 0
        self.attached_id = None
        self.error = None
        self.notice = None
        self.actions = {}
        self.watching = set()
        self.fetched_at = 0.0

    @property
    def rows(self):
        if self.mode == WATCHED:
            return watched_rows(self.sessions, self.watched)
        if self.mode == ADDING:
            return addable_rows(self.sessions, self.watched)
        if self.mode == MONITORS:
            return watched_rows(self.sessions, sorted(self.watching))
        return []

    def refresh(self):
        try:
            self.sessions = fetch_sessions()
            self.watching = open_watch_ids()
            self.error = None
        except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
            self.error = str(exc)
        self.clamp_cursor()
        self.fetched_at = time.monotonic()

    def clamp_cursor(self):
        self.cursor = min(self.cursor, max(0, len(self.rows) - 1))

    def set_watched(self, ids):
        self.watched = ids
        save_watched(ids)
        self.clamp_cursor()

    def draw(self):
        screen = self.screen
        screen.erase()
        height, width = screen.getmaxyx()
        width -= 1
        # y -> what a click on that row does: ("open", index) or ("cmd", name)
        self.actions = {}
        rows = self.rows
        footer = {
            WATCHED: ["h help"],
            ADDING: ["⏎/click watch", "esc back"],
            MONITORS: ["q close", "esc back"],
            HELP: ["esc back"],
        }[self.mode]
        footer_rows = pack(footer, width)
        lines = []

        def put(text, attr=0, action=None):
            lines.append((text, attr, action))

        if self.mode == WATCHED:
            busy = sum(1 for s in rows if s["phase"] in ("working", "busy"))
            put(f"WATCHING {len(rows)} · {busy} working", curses.A_BOLD)
        else:
            put({ADDING: f"ADD TO WATCH {len(rows)}", MONITORS: "OWN TMUX WINDOWS", HELP: "HELP"}[self.mode], curses.A_BOLD)
        for message in (self.error, self.notice):
            if message:
                for line in message.split("\n"):
                    for row in wrap(line, width, ""):
                        put(row, curses.color_pair(3))
        put("")
        if self.mode != WATCHED:
            put("← back", curses.color_pair(1) | curses.A_BOLD, ("cmd", "back"))
            put("")
        header_size = len(lines)
        if self.mode == HELP:
            for key, meaning in HELP_KEYS:
                for row in wrap(meaning, width, "  ", first=f"{key} "):
                    put(row)
            put("")
            for glyph, meaning in HELP_GLYPHS:
                for row in wrap(meaning, width, "  ", first=f"{glyph} "):
                    put(row)
        elif not rows:
            empty = {
                WATCHED: "Nothing watched yet. a: add, n: new, h: help",
                ADDING: "Every session is watched.",
                MONITORS: "None open. w on a session opens one.",
            }[self.mode]
            for row in wrap(empty, width, ""):
                put(row, curses.A_DIM)
        for index, s in enumerate(rows):
            attr = curses.A_REVERSE if index == self.cursor else 0
            if s["phase"] in ("working", "busy"):
                attr |= curses.color_pair(1)
            elif s["phase"] in ("needs_input", "waiting", "failed"):
                attr |= curses.color_pair(3)
            mark = "▸" if s["id"] == self.attached_id else GLYPHS.get(s["phase"], "·")
            for row in wrap(f"{mark} {s['name']}", width, "  "):
                put(row, attr | curses.A_BOLD, ("open", index))
            if self.mode == MONITORS:
                # Unindented so the whole command fits one row, ready to copy.
                for row in wrap(f"tmux attach -t {watch_name(s['id'])}", width, ""):
                    put(row, attr | curses.A_DIM, ("open", index))
                continue
            detail = s["phase"] if s["isRunning"] or s["phase"] == "missing" else f"{s['phase']} · exited"
            if s["cwd"]:
                detail += f" · {os.path.basename(s['cwd'])}"
            for row in wrap(detail, width, "  ", first="  "):
                put(row, attr | curses.A_DIM, ("open", index))
        header, body = lines[:header_size], lines[header_size:]
        space = height - len(footer_rows)
        size = max(0, space - header_size)
        selected = [i for i, line in enumerate(body) if line[2] == ("open", self.cursor)]
        # Help has no cursor: it stays where the keys or the wheel put it.
        first, last = (selected[0], selected[-1]) if selected else (self.top, self.top)
        self.top = scroll_top(self.top, first, last, size, len(body))
        visible = (header + body[self.top:self.top + size])[:space]
        for y, (text, attr, action) in enumerate(visible):
            screen.addstr(y, 0, clip(text, width), attr)
            if action:
                self.actions[y] = action
        for offset, row in enumerate(footer_rows):
            screen.addstr(height - len(footer_rows) + offset, 0, row, curses.A_DIM)
        screen.refresh()

    def activate(self, index):
        """Enter or click on a session row: open it, or watch it while adding."""
        rows = self.rows
        if not rows:
            return
        self.cursor = index
        session = rows[index]
        if self.mode == ADDING:
            self.set_watched([*self.watched, session["id"]])
            return
        if session["phase"] == "missing":
            self.notice = f"{session['id']} no longer exists; press x to unwatch"
            return
        attach(self.target, session["id"])
        self.attached_id = session["id"]

    def unwatch(self):
        """Only hides the session here; it keeps running."""
        rows = self.rows
        if self.mode != WATCHED or not rows:
            return
        session_id = rows[self.cursor]["id"]
        self.set_watched([i for i in self.watched if i != session_id])

    def confirm(self, question):
        """Asks in the bottom rows; only `y` agrees, any other key declines."""
        screen = self.screen
        height, width = screen.getmaxyx()
        rows = wrap(f"{question} y/n", width - 1, "")
        for offset, row in enumerate(rows):
            screen.move(height - len(rows) + offset, 0)
            screen.clrtoeol()
            screen.addstr(height - len(rows) + offset, 0, row, curses.color_pair(3) | curses.A_BOLD)
        screen.refresh()
        screen.timeout(-1)
        try:
            return screen.getch() == ord("y")
        finally:
            screen.timeout(250)

    def stop_selected(self):
        """
        Stops the process and unwatches it: a stopped session is one the person
        is done with. Its transcript stays; `a` can watch and reopen it later.
        """
        rows = self.rows
        if self.mode != WATCHED or not rows:
            return
        session = rows[self.cursor]
        if not session["isRunning"]:
            self.notice = f"{session['name']} is not running"
            return
        if not self.confirm(f"Stop {session['name']}?"):
            return
        if session["id"] == self.attached_id:
            # Its viewer would exit with it and leave the main pane dead.
            show_agent_view(self.target)
            self.attached_id = None
        try:
            stop_session(session["id"])
        except RuntimeError as exc:
            self.notice = f"stop failed: {exc}"
            return
        self.notice = None
        if session["id"] in self.watching:
            close_watch(session["id"])
            self.watching.discard(session["id"])
        self.set_watched([i for i in self.watched if i != session["id"]])
        self.refresh()

    def watch_selected(self):
        """Opens (or points back to) the session's own tmux, for a second terminal."""
        rows = self.rows
        if self.mode != WATCHED or not rows:
            return
        session = rows[self.cursor]
        if session["phase"] == "missing":
            self.notice = f"{session['id']} no longer exists"
            return
        if session["id"] not in self.watching:
            open_watch(session["id"])
            self.watching.add(session["id"])

    def close_watch_selected(self):
        rows = self.rows
        if self.mode not in (WATCHED, MONITORS) or not rows:
            return
        session_id = rows[self.cursor]["id"]
        if session_id not in self.watching:
            self.notice = "no watch window open for it"
            return
        close_watch(session_id)
        self.watching.discard(session_id)
        self.notice = None

    def rename_selected(self):
        """Running sessions only: attaching an exited one to rename it would restart it."""
        rows = self.rows
        if self.mode != WATCHED or not rows:
            return
        session = rows[self.cursor]
        if not session["isRunning"]:
            self.notice = f"{session['name']} is not running; open it first"
            return
        name = self.ask(f"Rename {session['name']} to", session["name"])
        if not name or name == session["name"]:
            return
        self.notice = "renaming…"
        self.draw()
        try:
            rename_session(session["id"], name)
        except (RuntimeError, subprocess.CalledProcessError) as exc:
            self.notice = f"rename failed: {exc}"
            return
        self.notice = None
        self.refresh()

    def switch_mode(self, mode):
        self.mode = mode
        self.cursor = 0
        self.top = 0
        self.notice = None

    def default_cwd(self):
        """New work usually belongs next to the session open on the left."""
        session = self.sessions.get(self.attached_id)
        return main_repo_dir(session["cwd"]) if session else os.getcwd()

    def ask(self, label, default=""):
        """
        One line of input in the bottom rows; get_wch keeps CJK input intact,
        which getstr (bytes) does not. Returns None on Esc.
        """
        screen = self.screen
        height, width = screen.getmaxyx()
        text = default
        curses.curs_set(1)
        screen.timeout(-1)
        try:
            while True:
                for row in (height - 3, height - 2, height - 1):
                    screen.move(row, 0)
                    screen.clrtoeol()
                screen.addstr(height - 3, 0, clip(label, width - 1), curses.A_BOLD)
                tail = text
                while sum(map(cell_width, tail)) > width - 2:
                    tail = tail[1:]
                screen.addstr(height - 2, 0, f"> {tail}")
                screen.addstr(height - 1, 0, clip("⏎ ok  esc cancel", width - 1), curses.A_DIM)
                screen.move(height - 2, min(width - 1, 2 + sum(map(cell_width, tail))))
                screen.refresh()
                char = screen.get_wch()
                if char in ("\n", "\r", curses.KEY_ENTER):
                    return text.strip()
                if char == "\x1b":
                    return None
                if char in (curses.KEY_BACKSPACE, "\x7f", "\b"):
                    text = text[:-1]
                elif isinstance(char, str) and char.isprintable():
                    text += char
        finally:
            curses.curs_set(0)
            screen.timeout(250)

    def new_session(self):
        """
        Only the name is asked here; the conversation happens in the main pane,
        not in the narrow sidebar. The directory is the open session's.
        """
        name = self.ask("New session name (⏎: none)")
        if name is None:
            return
        try:
            session_id = create_session(name, self.default_cwd())
        except (RuntimeError, OSError) as exc:
            self.notice = f"new session failed: {exc}"
            return
        self.switch_mode(WATCHED)
        self.set_watched([*self.watched, session_id])
        attach(self.target, session_id)
        self.attached_id = session_id
        self.refresh()

    def command(self, name):
        if name == "back":
            self.switch_mode(WATCHED)

    def toggle(self, mode):
        """h, l and a open their view, and close it again from inside it."""
        self.switch_mode(WATCHED if self.mode == mode else mode)

    def move(self, step):
        """Moves the cursor, which the view follows; help has none, so it scrolls."""
        if self.mode == HELP:
            self.top = max(0, self.top + step)
        else:
            self.cursor = max(0, min(len(self.rows) - 1, self.cursor + step))

    def handle(self, key):
        # Keys that change sessions act only on the watch list, so a stray
        # press on the help or add view cannot stop or rename anything.
        on_list = {
            ord("n"): self.new_session,
            ord("x"): self.unwatch,
            ord("s"): self.stop_selected,
            ord("r"): self.rename_selected,
            ord("w"): self.watch_selected,
        }
        views = {ord("h"): HELP, ord("l"): MONITORS, ord("a"): ADDING}
        if key in (curses.KEY_UP, ord("k")):
            self.move(-1)
        elif key in (curses.KEY_DOWN, ord("j")):
            self.move(1)
        elif key in (curses.KEY_ENTER, 10, 13):
            self.activate(self.cursor)
        elif key in views:
            self.toggle(views[key])
        elif key == 27:
            self.switch_mode(WATCHED)
        elif key == ord("q"):
            self.close_watch_selected()
        elif key == ord("Q"):
            close_layout(self.target)
        elif key in on_list and self.mode == WATCHED:
            on_list[key]()
        elif key == curses.KEY_MOUSE:
            try:
                _, _, my, _, state = curses.getmouse()
            except curses.error:
                # ncurses reports KEY_MOUSE for sequences it then cannot decode
                # (seen from VS Code's terminal through tmux); they carry no click.
                log("ignored a mouse event ncurses could not decode")
                return
            if os.environ.get("CLAUDE_SESSIONS_DEBUG_MOUSE"):
                log(f"mouse y={my} state={state:#x} mode={self.mode} action={self.actions.get(my)}")
            # One click arrives as press then release; acting on both fired the
            # row that the press redrew under the pointer (back -> new session).
            # Only the release acts: from VS Code through tmux the press often
            # carries a stale row while the release is where the person clicked
            # (seen with CLAUDE_SESSIONS_DEBUG_MOUSE).
            if state & (curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED):
                self.click(my)
            elif state & WHEEL_UP:
                self.move(-1)
            elif state & WHEEL_DOWN:
                self.move(1)

    def click(self, y):
        kind, value = self.actions.get(y, (None, None))
        if kind == "open":
            self.activate(value)
        elif kind == "cmd":
            self.command(value)

    def run(self):
        curses.curs_set(0)
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        curses.mouseinterval(0)
        self.screen.timeout(250)
        self.refresh()
        while True:
            if time.monotonic() - self.fetched_at >= REFRESH_SECONDS:
                self.refresh()
            self.draw()
            key = self.screen.getch()
            if key != -1:
                self.handle(key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, help="tmux pane id that shows the opened session")
    args = parser.parse_args()
    os.environ.setdefault("ESCDELAY", "25")
    curses.wrapper(lambda screen: SessionList(screen, args.target).run())


if __name__ == "__main__":
    main()
