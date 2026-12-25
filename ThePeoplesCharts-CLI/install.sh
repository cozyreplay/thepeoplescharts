#!/usr/bin/env bash
# Install The People's Charts CLI on macOS or Linux: adds the "peopleschart" command for your user.
#   bash install.sh              install or update
#   bash install.sh --uninstall  remove
set -e
cd "$(dirname "$0")"

APP_DIR="$HOME/.local/share/peopleschart"
BIN_DIR="$HOME/.local/bin"
COMMAND="$BIN_DIR/peopleschart"

if [ "$1" = "--uninstall" ]; then
    rm -f "$COMMAND" "$APP_DIR/peopleschart.pyz"
    rmdir "$APP_DIR" 2>/dev/null || true
    echo "Removed the peopleschart command. Your decisions.json files were kept."
    exit 0
fi

PY=""
for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
        PY="$("$candidate" -c 'import sys; print(sys.executable)')"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/"
    exit 1
fi

mkdir -p "$APP_DIR" "$BIN_DIR"
"$PY" build.py "$APP_DIR/peopleschart.pyz"
printf '#!/bin/sh\nexec "%s" "%s" "$@"\n' "$PY" "$APP_DIR/peopleschart.pyz" > "$COMMAND"
chmod +x "$COMMAND"
echo "Installed: $COMMAND"

case ":$PATH:" in
    *":$BIN_DIR:"*)
        echo "Type: peopleschart"
        exit 0 ;;
esac

# Put ~/.local/bin on the PATH for new terminals.
LINE='export PATH="$HOME/.local/bin:$PATH"'
case "$(basename "${SHELL:-sh}")" in
    zsh)  PROFILE="${ZDOTDIR:-$HOME}/.zshrc" ;;
    bash) if [ "$(uname)" = "Darwin" ]; then PROFILE="$HOME/.bash_profile"; else PROFILE="$HOME/.bashrc"; fi ;;
    fish) PROFILE="$HOME/.config/fish/config.fish"; LINE='fish_add_path "$HOME/.local/bin"' ;;
    *)    PROFILE="$HOME/.profile" ;;
esac
mkdir -p "$(dirname "$PROFILE")"
grep -qxF "$LINE" "$PROFILE" 2>/dev/null || printf '\n%s\n' "$LINE" >> "$PROFILE"
echo "Added $BIN_DIR to your PATH in $PROFILE."
echo "Open a new terminal, then type: peopleschart"
