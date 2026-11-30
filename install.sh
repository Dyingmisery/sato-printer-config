#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Install sato-config without pip. On Unraid the default directory is the
# persistent flash path /boot/config/sato-config.
set -eu

BASE_URL="${SATO_CONFIG_URL:-https://raw.githubusercontent.com/Dyingmisery/sato-printer-config/main}"

if [ -n "${1:-}" ]; then
  DEST=$1
elif [ -d /boot/config ]; then
  DEST=/boot/config/sato-config
else
  DEST=/usr/local/lib/sato-config
fi

FILES="
sato-config
sato_config/__init__.py
sato_config/__main__.py
sato_config/sbpl.py
sato_config/commands.py
sato_config/status.py
sato_config/graphics.py
sato_config/transport.py
sato_config/config.py
sato_config/cli.py
sato_config/tui.py
"

mkdir -p "$DEST/sato_config"

if [ -n "${SATO_CONFIG_SRC:-}" ]; then
  for file in $FILES; do
    cp "$SATO_CONFIG_SRC/$file" "$DEST/$file"
  done
else
  for file in $FILES; do
    curl -fsSL "$BASE_URL/$file" -o "$DEST/$file"
  done
fi

chmod 755 "$DEST/sato-config"

if [ -d /usr/local/bin ] && [ -w /usr/local/bin ] && [ ! -d /boot/config ]; then
  ln -sfn "$DEST/sato-config" /usr/local/bin/sato-config
  echo "Command: sato-config --host 192.168.1.50"
else
  echo "Command: $DEST/sato-config --host 192.168.1.50"
fi

echo "Installed to $DEST"
