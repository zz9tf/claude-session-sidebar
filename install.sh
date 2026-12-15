#!/usr/bin/env bash
# Installs the `tmclaude` command: a tmux layout with the open Claude Code
# session on the left and a list of watched sessions on the right.
#
#   ./install.sh               from a clone of this repository
#   curl -fsSL https://raw.githubusercontent.com/zz9tf/claude-session-sidebar/main/install.sh | bash
#   ./install.sh --uninstall   removes the command (keeps the watch list)
set -euo pipefail

REPO_URL="https://github.com/zz9tf/claude-session-sidebar.git"
CLONE_DIR="${CLAUDE_SESSIONS_HOME:-$HOME/.local/share/claude-session-sidebar}"
BIN_DIR="${CLAUDE_SESSIONS_BIN_DIR:-$HOME/.local/bin}"
LINK="$BIN_DIR/tmclaude"
PATH_MARKER="# added by the claude-session-sidebar installer"

fail() {
  echo "tmclaude install: $*" >&2
  exit 1
}

check_platform() {
  case "$(uname -s)" in
    Linux | Darwin) ;;
    MINGW* | MSYS* | CYGWIN*)
      fail "Windows is not supported directly (no tmux or curses). Install WSL (wsl --install), then run this installer inside it." ;;
    *) fail "unsupported system: $(uname -s)" ;;
  esac
}

check_dependencies() {
  command -v tmux >/dev/null || fail "tmux not found; install it (brew install tmux / apt install tmux / module load tmux)."
  local major minor
  read -r major minor < <(tmux -V | sed -E 's/[^0-9]*([0-9]+)\.([0-9]+).*/\1 \2/')
  if (( major < 2 || (major == 2 && minor < 1) )); then
    fail "tmux $major.$minor is too old; 2.1 or newer is needed (mouse support)."
  fi

  command -v python3 >/dev/null || fail "python3 not found."
  python3 -c 'import sys, curses; sys.exit(sys.version_info < (3, 7))' 2>/dev/null \
    || fail "python3 3.7+ with the curses module is needed."

  command -v claude >/dev/null || fail "Claude Code (claude) not found on PATH; install and log in first."
  claude agents --help 2>/dev/null | grep -q -- '--json' \
    || fail "this Claude Code has no 'claude agents --json'; update it (claude update)."
}

# Run from a clone: use it in place. Piped from curl: clone, or update the clone.
locate_repo() {
  local src="${BASH_SOURCE[0]:-}"
  if [[ -n "$src" && -f "$src" ]]; then
    local dir
    dir="$(cd "$(dirname "$src")" && pwd)"
    if [[ -x "$dir/bin/tmclaude" && -f "$dir/bin/session_list.py" ]]; then
      echo "$dir"
      return
    fi
  fi
  command -v git >/dev/null || fail "git is needed to download the tool."
  if [[ -d "$CLONE_DIR/.git" ]]; then
    git -C "$CLONE_DIR" pull --ff-only --quiet >&2
  else
    mkdir -p "$(dirname "$CLONE_DIR")"
    git clone --quiet "$REPO_URL" "$CLONE_DIR" >&2
  fi
  echo "$CLONE_DIR"
}

shell_rc() {
  case "$(basename "${SHELL:-}")" in
    zsh) echo "$HOME/.zshrc" ;;
    bash) echo "$HOME/.bashrc" ;;
    *) echo "$HOME/.profile" ;;
  esac
}

ensure_on_path() {
  case ":$PATH:" in
    *":$BIN_DIR:"*) return ;;
  esac
  local rc
  rc="$(shell_rc)"
  if ! grep -qF "$PATH_MARKER" "$rc" 2>/dev/null; then
    printf '\n%s\nexport PATH="%s:$PATH"\n' "$PATH_MARKER" "$BIN_DIR" >> "$rc"
    echo "Added $BIN_DIR to PATH in $rc."
  fi
  echo "Open a new terminal (or run: source $rc) before typing tmclaude."
}

install() {
  check_platform
  check_dependencies
  local repo
  repo="$(locate_repo)"
  mkdir -p "$BIN_DIR"
  ln -sfn "$repo/bin/tmclaude" "$LINK"
  echo "Installed: $LINK -> $repo/bin/tmclaude"
  ensure_on_path
  echo "Run: tmclaude"
}

uninstall() {
  if [[ -L "$LINK" ]]; then
    rm "$LINK"
    echo "Removed $LINK."
  else
    echo "Nothing to remove at $LINK."
  fi
  echo "Kept: your watch list in ~/.config/claude-session-sidebar and any PATH line in $(shell_rc)."
}

case "${1:-}" in
  "") install ;;
  --uninstall) uninstall ;;
  *) fail "unknown option: $1 (use --uninstall to remove)" ;;
esac
