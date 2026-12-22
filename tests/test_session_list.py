import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("session_list", ROOT / "bin" / "session_list.py")
session_list = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session_list)

SESSIONS = [
    {"id": "a", "name": "old done", "status": None, "pid": None, "state": "done", "cwd": "/x", "startedAt": 1},
    {"id": "b", "name": "worker", "status": "busy", "state": "working", "cwd": "/x", "startedAt": 2, "pid": 9},
    {"name": "repl", "status": "idle", "cwd": "/x", "startedAt": 3, "kind": "interactive", "pid": 8},
    {"id": "c", "name": "new done", "status": "idle", "state": "done", "cwd": "/x", "startedAt": 4, "pid": 7},
]


def fetched():
    completed = subprocess.CompletedProcess([], 0, stdout=json.dumps(SESSIONS))
    with mock.patch.object(session_list.subprocess, "run", return_value=completed) as run:
        sessions = session_list.fetch_sessions()
    return sessions, run


class FetchSessionsTest(unittest.TestCase):
    def test_keeps_background_sessions_by_id_including_exited(self):
        sessions, run = fetched()

        self.assertEqual(run.call_args.args[0], ["claude", "agents", "--json", "--all"])
        self.assertEqual(sorted(sessions), ["a", "b", "c"])
        self.assertFalse(sessions["a"]["isRunning"])
        self.assertTrue(sessions["b"]["isRunning"])


class MainRepoDirTest(unittest.TestCase):
    def test_worktree_maps_to_its_repo_whether_or_not_it_still_exists(self):
        with tempfile.TemporaryDirectory() as repo:
            worktree = pathlib.Path(repo, ".claude", "worktrees", "kept")
            worktree.mkdir(parents=True)

            self.assertEqual(session_list.main_repo_dir(str(worktree)), repo)
            self.assertEqual(session_list.main_repo_dir(f"{repo}/.claude/worktrees/gone"), repo)

    def test_plain_directory_is_kept_and_a_missing_one_uses_its_parent(self):
        with tempfile.TemporaryDirectory() as repo:
            self.assertEqual(session_list.main_repo_dir(repo), repo)
            self.assertEqual(session_list.main_repo_dir(f"{repo}/gone/deeper"), repo)


class WatchListTest(unittest.TestCase):
    def test_watched_rows_rank_working_first_and_keep_missing_ids(self):
        sessions, _ = fetched()

        rows = session_list.watched_rows(sessions, ["a", "gone", "b"])

        self.assertEqual([r["id"] for r in rows], ["b", "a", "gone"])
        self.assertEqual(rows[2]["phase"], "missing")

    def test_addable_rows_are_unwatched_newest_first(self):
        sessions, _ = fetched()

        self.assertEqual([r["id"] for r in session_list.addable_rows(sessions, ["b"])], ["c", "a"])

    def test_addable_rows_put_blocked_first_and_exited_last(self):
        sessions, _ = fetched()
        sessions["d"] = {"id": "d", "name": "resumed", "phase": "blocked", "isRunning": True, "startedAt": 0}
        sessions["e"] = {"id": "e", "name": "stopped new", "phase": "done", "isRunning": False, "startedAt": 9}

        self.assertEqual([r["id"] for r in session_list.addable_rows(sessions, [])], ["d", "c", "b", "e", "a"])

    def test_round_trips_watch_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "nested" / "watched.json"
            self.assertEqual(session_list.load_watched(path), [])

            session_list.save_watched(["b", "c"], path)

            self.assertEqual(session_list.load_watched(path), ["b", "c"])


class ClipTest(unittest.TestCase):
    def test_keeps_indent_and_collapses_whitespace(self):
        self.assertEqual(session_list.clip("  done ·\n Desktop", 40), "  done · Desktop")

    def test_counts_cjk_as_two_cells(self):
        self.assertEqual(session_list.clip("Lab notes 框架搭建", 14), "Lab notes 框…")


class WrapTest(unittest.TestCase):
    def test_breaks_at_the_last_space_that_fits(self):
        self.assertEqual(
            session_list.wrap("● claude code multi-agent sidebar", 28, "  "),
            ["● claude code multi-agent", "  sidebar"],
        )

    def test_breaks_cjk_by_cell_width(self):
        self.assertEqual(session_list.wrap("框架搭建整理", 6, "  "), ["框架搭", "  建整", "  理"])

    def test_breaks_a_word_longer_than_a_row(self):
        self.assertEqual(session_list.wrap("abcdefghij", 4, "  "), ["abcd", "  ef", "  gh", "  ij"])

    def test_ends_when_the_pane_is_narrower_than_the_indent(self):
        self.assertEqual(session_list.wrap("abc", 1, "  "), ["a", "  b", "  c"])

    def test_first_row_prefix_survives_whitespace_collapse(self):
        self.assertEqual(session_list.wrap("done ·\n Desktop", 40, "  ", first="  "), ["  done · Desktop"])


class AttachTest(unittest.TestCase):
    def test_respawns_main_pane_and_focuses_it(self):
        with mock.patch.object(session_list.subprocess, "run") as run:
            session_list.attach("%1", "abc")

        self.assertEqual(
            [c.args[0] for c in run.call_args_list],
            [
                ["tmux", "respawn-pane", "-k", "-t", "%1", "claude attach abc"],
                ["tmux", "select-pane", "-t", "%1"],
            ],
        )


class CreateSessionTest(unittest.TestCase):
    def test_returns_id_from_colored_output(self):
        output = "backgrounded · \x1b[36m1a2b3c4d\x1b[39m · topic\n"
        completed = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
        with mock.patch.object(session_list.subprocess, "run", return_value=completed) as run:
            session_id = session_list.create_session("topic", "/w")

        self.assertEqual(session_id, "1a2b3c4d")
        self.assertEqual(run.call_args.args[0], ["claude", "--bg", "--name", "topic"])
        self.assertEqual(run.call_args.kwargs["cwd"], "/w")

    def test_omits_name_when_blank(self):
        completed = subprocess.CompletedProcess([], 0, stdout="backgrounded · ab12 · x", stderr="")
        with mock.patch.object(session_list.subprocess, "run", return_value=completed) as run:
            session_list.create_session("", "/w")

        self.assertEqual(run.call_args.args[0], ["claude", "--bg"])

    def test_raises_with_cli_message(self):
        completed = subprocess.CompletedProcess([], 1, stdout="Workspace not trusted. Run claude\n", stderr="")
        with mock.patch.object(session_list.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(RuntimeError, "Workspace not trusted"):
                session_list.create_session("", "/w")


class MouseTest(unittest.TestCase):
    def click(self, sidebar, y):
        """A real click: press, then release on the same row, each followed by a redraw."""
        for state in (session_list.curses.BUTTON1_PRESSED, session_list.curses.BUTTON1_RELEASED):
            with mock.patch.object(session_list.curses, "getmouse", return_value=(0, 2, y, 0, state)):
                sidebar.handle(session_list.curses.KEY_MOUSE)
            sidebar.actions = layout(sidebar)

    def sidebar(self):
        with mock.patch.object(session_list, "load_watched", return_value=[]):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        sidebar.actions = layout(sidebar)
        return sidebar

    def test_back_click_does_not_start_a_new_session(self):
        sidebar = self.sidebar()
        sidebar.switch_mode(session_list.ADDING)
        sidebar.actions = layout(sidebar)

        with mock.patch.object(sidebar, "new_session") as new_session:
            self.click(sidebar, 2)

        self.assertEqual(sidebar.mode, session_list.WATCHED)
        new_session.assert_not_called()

    def test_the_release_row_clicks_not_the_press_row(self):
        sidebar = self.sidebar()
        sidebar.switch_mode(session_list.ADDING)
        sidebar.actions = layout(sidebar)
        events = [
            (0, 2, 6, 0, session_list.curses.BUTTON1_PRESSED),   # stale row: session "a"
            (0, 2, 4, 0, session_list.curses.BUTTON1_RELEASED),  # clicked row: session "c"
        ]

        with mock.patch.object(session_list.curses, "getmouse", side_effect=events), \
                mock.patch.object(session_list, "save_watched"):
            sidebar.handle(session_list.curses.KEY_MOUSE)
            sidebar.handle(session_list.curses.KEY_MOUSE)

        self.assertEqual(sidebar.watched, ["c"])

    def test_undecodable_mouse_event_is_skipped_and_logged(self):
        sidebar = self.sidebar()
        error = session_list.curses.error("getmouse() returned ERR")

        with mock.patch.object(session_list.curses, "getmouse", side_effect=error), \
                mock.patch.object(session_list, "log") as log:
            sidebar.handle(session_list.curses.KEY_MOUSE)

        log.assert_called_once()

    def test_watching_click_adds_only_the_clicked_session(self):
        sidebar = self.sidebar()
        sidebar.switch_mode(session_list.ADDING)
        sidebar.actions = layout(sidebar)

        with mock.patch.object(session_list, "save_watched"):
            self.click(sidebar, 4)

        self.assertEqual(sidebar.watched, ["c"])


def layout(sidebar):
    """The click map draw() builds, without a screen: header, blank, [back, blank,] two rows per session."""
    if sidebar.mode == session_list.WATCHED:
        actions = {}
        first = 2
    else:
        actions = {2: ("cmd", "back")}
        first = 4
    for index in range(len(sidebar.rows)):
        actions[first + 2 * index] = actions[first + 2 * index + 1] = ("open", index)
    return actions


class FakeScreen:
    def __init__(self, height, width=28):
        self.size = (height, width)

    def getmaxyx(self):
        return self.size

    def erase(self):
        self.text = {}

    def addstr(self, y, x, text, attr=0):
        assert 0 <= y < self.size[0], y
        self.text[y] = text

    def refresh(self):
        pass


class ScrollTest(unittest.TestCase):
    def sidebar(self, height=12):
        with mock.patch.object(session_list, "load_watched", return_value=[]):
            sidebar = session_list.SessionList(FakeScreen(height), "%1")
        sidebar.sessions = {
            f"s{i}": {"id": f"s{i}", "name": f"name{i}", "phase": "idle", "isRunning": True,
                      "cwd": "/x", "startedAt": 100 - i}
            for i in range(20)
        }
        sidebar.switch_mode(session_list.ADDING)
        return sidebar

    def draw(self, sidebar):
        with mock.patch.object(session_list.curses, "color_pair", return_value=0):
            sidebar.draw()
        return list(sidebar.screen.text.values())

    def test_the_view_follows_the_cursor_both_ways(self):
        sidebar = self.sidebar()
        steps = [ord("j")] * 19 + [ord("k")] * 19
        for key in steps:
            sidebar.handle(key)
            shown = self.draw(sidebar)
            self.assertIn(f"○ {sidebar.rows[sidebar.cursor]['name']}", shown)
            self.assertIn("← back", shown)
        self.assertEqual((sidebar.cursor, sidebar.top), (0, 0))

    def test_click_after_scrolling_hits_the_row_shown(self):
        sidebar = self.sidebar()
        sidebar.cursor = 19
        self.draw(sidebar)
        for y, (kind, index) in sidebar.actions.items():
            if kind == "open" and sidebar.screen.text[y].startswith("○"):
                self.assertEqual(sidebar.screen.text[y], f"○ {sidebar.rows[index]['name']}")

    def test_wheel_moves(self):
        sidebar = self.sidebar()
        for state, cursor in ((session_list.WHEEL_DOWN, 1), (session_list.WHEEL_UP, 0)):
            with mock.patch.object(session_list.curses, "getmouse", return_value=(0, 2, 5, 0, state)):
                sidebar.handle(session_list.curses.KEY_MOUSE)
            self.assertEqual(sidebar.cursor, cursor)

    def test_help_scrolls_to_its_last_line_and_stops(self):
        sidebar = self.sidebar()
        sidebar.switch_mode(session_list.HELP)
        for _ in range(60):
            sidebar.handle(ord("j"))
            shown = self.draw(sidebar)
        self.assertIn("▸ open on the left", shown)
        top = sidebar.top
        sidebar.handle(ord("k"))
        self.draw(sidebar)
        self.assertEqual(sidebar.top, top - 1)

    def test_tiny_pane_does_not_crash(self):
        for height in range(2, 8):
            self.draw(self.sidebar(height))


class StopTest(unittest.TestCase):
    def sidebar(self, watched):
        with mock.patch.object(session_list, "load_watched", return_value=watched):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        return sidebar

    def test_stop_session_runs_claude_stop(self):
        completed = subprocess.CompletedProcess([], 0, stdout="stopped b\n", stderr="")
        with mock.patch.object(session_list.subprocess, "run", return_value=completed) as run:
            session_list.stop_session("b")

        self.assertEqual(run.call_args.args[0], ["claude", "stop", "b"])

    def test_stop_session_raises_with_cli_message(self):
        completed = subprocess.CompletedProcess([], 1, stdout="", stderr="no session zz\n")
        with mock.patch.object(session_list.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(RuntimeError, "no session zz"):
                session_list.stop_session("zz")

    def test_confirmed_stop_stops_and_unwatches_the_selected_session(self):
        sidebar = self.sidebar(["c", "b"])
        with mock.patch.object(sidebar, "confirm", return_value=True), \
                mock.patch.object(session_list, "stop_session") as stop, \
                mock.patch.object(session_list, "save_watched") as save, \
                mock.patch.object(sidebar, "refresh"):
            sidebar.handle(ord("s"))

        stop.assert_called_once_with("b")
        self.assertEqual(sidebar.watched, ["c"])
        save.assert_called_once_with(["c"])

    def test_declined_stop_does_nothing(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(sidebar, "confirm", return_value=False), \
                mock.patch.object(session_list, "stop_session") as stop:
            sidebar.handle(ord("s"))

        stop.assert_not_called()
        self.assertEqual(sidebar.watched, ["b"])

    def test_exited_session_is_not_stopped_again(self):
        sidebar = self.sidebar(["a"])
        with mock.patch.object(sidebar, "confirm") as confirm, \
                mock.patch.object(session_list, "stop_session") as stop:
            sidebar.handle(ord("s"))

        confirm.assert_not_called()
        stop.assert_not_called()
        self.assertIn("not running", sidebar.notice)

    def test_failed_stop_is_shown(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(sidebar, "confirm", return_value=True), \
                mock.patch.object(session_list, "stop_session", side_effect=RuntimeError("boom")):
            sidebar.handle(ord("s"))

        self.assertEqual(sidebar.notice, "stop failed: boom")
        self.assertEqual(sidebar.watched, ["b"])


class PackTest(unittest.TestCase):
    def test_keeps_each_key_with_its_label(self):
        rows = session_list.pack(["⏎ open", "n new", "a add", "x hide", "s stop", "r rename"], 27)

        self.assertEqual(rows, ["⏎ open  n new  a add", "x hide  s stop  r rename"])


class RenameTest(unittest.TestCase):
    def sidebar(self, watched):
        with mock.patch.object(session_list, "load_watched", return_value=watched):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        return sidebar

    def test_renames_the_selected_running_session(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(sidebar, "ask", return_value="api work"), \
                mock.patch.object(sidebar, "draw"), \
                mock.patch.object(sidebar, "refresh"), \
                mock.patch.object(session_list, "rename_session") as rename:
            sidebar.handle(ord("r"))

        rename.assert_called_once_with("b", "api work")
        self.assertIsNone(sidebar.notice)

    def test_unchanged_or_cancelled_name_does_nothing(self):
        for answer in (None, "", "worker"):
            sidebar = self.sidebar(["b"])
            with mock.patch.object(sidebar, "ask", return_value=answer), \
                    mock.patch.object(session_list, "rename_session") as rename:
                sidebar.handle(ord("r"))

            rename.assert_not_called()

    def test_exited_session_is_not_renamed(self):
        sidebar = self.sidebar(["a"])
        with mock.patch.object(sidebar, "ask") as ask, \
                mock.patch.object(session_list, "rename_session") as rename:
            sidebar.handle(ord("r"))

        ask.assert_not_called()
        rename.assert_not_called()
        self.assertIn("not running", sidebar.notice)

    def test_failed_rename_is_shown(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(sidebar, "ask", return_value="api work"), \
                mock.patch.object(sidebar, "draw"), \
                mock.patch.object(session_list, "rename_session", side_effect=RuntimeError("timed out")):
            sidebar.handle(ord("r"))

        self.assertEqual(sidebar.notice, "rename failed: timed out")


class StopAttachedTest(unittest.TestCase):
    def sidebar(self, watched, attached):
        with mock.patch.object(session_list, "load_watched", return_value=watched):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        sidebar.attached_id = attached
        return sidebar

    def stop(self, sidebar):
        calls = mock.Mock()
        with mock.patch.object(sidebar, "confirm", return_value=True), \
                mock.patch.object(session_list, "show_agent_view", calls.show_agent_view), \
                mock.patch.object(session_list, "stop_session", calls.stop_session), \
                mock.patch.object(session_list, "save_watched"), \
                mock.patch.object(sidebar, "refresh"):
            sidebar.handle(ord("s"))
        return calls

    def test_stopping_the_open_session_first_returns_the_main_pane_to_agent_view(self):
        sidebar = self.sidebar(["b"], attached="b")

        calls = self.stop(sidebar)

        self.assertEqual(calls.mock_calls, [mock.call.show_agent_view("%1"), mock.call.stop_session("b")])
        self.assertIsNone(sidebar.attached_id)

    def test_stopping_another_session_leaves_the_main_pane_alone(self):
        sidebar = self.sidebar(["b", "c"], attached="c")

        calls = self.stop(sidebar)

        self.assertEqual(calls.mock_calls, [mock.call.stop_session("b")])
        self.assertEqual(sidebar.attached_id, "c")


class WatchWindowTest(unittest.TestCase):
    def sidebar(self, watched):
        with mock.patch.object(session_list, "load_watched", return_value=watched):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        return sidebar

    def test_open_watch_starts_a_detached_tmux_attached_to_the_session(self):
        with mock.patch.object(session_list.subprocess, "run") as run:
            session_list.open_watch("b")

        self.assertEqual(
            run.call_args.args[0],
            ["tmux", "new-session", "-d", "-s", "cw-b", "claude attach b"],
        )

    def test_open_watch_ids_reads_only_watch_sessions(self):
        listing = subprocess.CompletedProcess([], 0, stdout="claude-sessions\ncw-b\nother\n")
        with mock.patch.object(session_list.subprocess, "run", return_value=listing):
            self.assertEqual(session_list.open_watch_ids(), {"b"})

    def test_w_opens_once_and_writes_nothing_on_the_watch_list(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(session_list, "open_watch") as open_watch:
            sidebar.handle(ord("w"))
            sidebar.handle(ord("w"))

        open_watch.assert_called_once_with("b")
        self.assertIsNone(sidebar.notice)

    def test_l_lists_open_windows_and_q_closes_the_selected_one(self):
        sidebar = self.sidebar(["b", "c"])
        sidebar.watching = {"c"}

        sidebar.handle(ord("l"))
        self.assertEqual(sidebar.mode, session_list.MONITORS)
        self.assertEqual([r["id"] for r in sidebar.rows], ["c"])

        with mock.patch.object(session_list, "close_watch") as close_watch:
            sidebar.handle(ord("q"))
        close_watch.assert_called_once_with("c")

        sidebar.handle(27)
        self.assertEqual(sidebar.mode, session_list.WATCHED)



    def test_q_closes_the_open_watch_window(self):
        sidebar = self.sidebar(["b"])
        sidebar.watching = {"b"}
        with mock.patch.object(session_list, "close_watch") as close_watch:
            sidebar.handle(ord("q"))

        close_watch.assert_called_once_with("b")
        self.assertEqual(sidebar.watching, set())

    def test_q_without_a_watch_window_only_says_so(self):
        sidebar = self.sidebar(["b"])
        with mock.patch.object(session_list, "close_watch") as close_watch:
            sidebar.handle(ord("q"))

        close_watch.assert_not_called()
        self.assertIn("no watch window", sidebar.notice)

    def test_stopping_a_session_closes_its_watch_window(self):
        sidebar = self.sidebar(["b"])
        sidebar.watching = {"b"}
        with mock.patch.object(sidebar, "confirm", return_value=True), \
                mock.patch.object(session_list, "stop_session"), \
                mock.patch.object(session_list, "save_watched"), \
                mock.patch.object(session_list, "close_watch") as close_watch, \
                mock.patch.object(sidebar, "refresh"):
            sidebar.handle(ord("s"))

        close_watch.assert_called_once_with("b")


class ViewsTest(unittest.TestCase):
    def sidebar(self):
        with mock.patch.object(session_list, "load_watched", return_value=["b"]):
            sidebar = session_list.SessionList(None, "%1")
        sidebar.sessions, _ = fetched()
        return sidebar

    def test_h_opens_help_and_esc_or_h_returns(self):
        sidebar = self.sidebar()
        for back in (27, ord("h")):
            sidebar.handle(ord("h"))
            self.assertEqual(sidebar.mode, session_list.HELP)
            sidebar.handle(back)
            self.assertEqual(sidebar.mode, session_list.WATCHED)

    def test_session_keys_do_nothing_outside_the_watch_list(self):
        sidebar = self.sidebar()
        sidebar.handle(ord("h"))
        with mock.patch.object(sidebar, "stop_selected") as stop, \
                mock.patch.object(sidebar, "new_session") as new, \
                mock.patch.object(sidebar, "watch_selected") as watch:
            for key in "snw":
                sidebar.handle(ord(key))

        stop.assert_not_called()
        new.assert_not_called()
        watch.assert_not_called()

    def test_help_lists_every_view_key(self):
        keys = {key for key, _ in session_list.HELP_KEYS}
        self.assertTrue({"n", "a", "x", "s", "r", "w", "l", "q", "Q", "h", "esc"} <= keys)

    def test_Q_closes_the_layout_from_any_view(self):
        for view_key in (None, ord("h"), ord("l"), ord("a")):
            sidebar = self.sidebar()
            if view_key:
                sidebar.handle(view_key)
            with mock.patch.object(session_list, "close_layout") as close_layout:
                sidebar.handle(ord("Q"))

            close_layout.assert_called_once_with("%1")

    def test_close_layout_kills_the_tmux_session_of_the_main_pane(self):
        with mock.patch.object(session_list.subprocess, "run") as run:
            session_list.close_layout("%7")

        self.assertEqual(run.call_args.args[0], ["tmux", "kill-session", "-t", "%7"])


if __name__ == "__main__":
    unittest.main()
