#!/usr/bin/env bash
# Instala FLACo! local para tu usuario.   ./install.sh            instalar o actualizar
#                                         ./install.sh --quitar   desinstalar
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/flaco-local/app"
BIN="$HOME/.local/bin/flaco-local"
DESK="$DATA/applications/flaco-local.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/flaco-local.svg"
CTL="$HOME/.local/bin/flaco-local-ctl"

if [ "$(id -u)" = 0 ]; then echo "Corrélo con tu usuario, sin sudo."; exit 1; fi

if [ "${1:-}" = "--quitar" ]; then
  rm -rf "$APP"; rm -f "$DATA/applications/flaco-local-plugin.desktop" "$DATA/mime/packages/flaco-plugin.xml" "$BIN" "$DESK" "$ICON" "$CTL"
  echo "Listo. Tus playlists y ajustes quedan en $DATA/flaco-local y ~/.config/flaco-local."
  exit 0
fi

if command -v pacman >/dev/null; then
  PKGS=(python python-flask python-numpy python-mutagen python-gobject python-cairo vlc vlc-plugins-all gtk3 librsvg webkit2gtk-4.1 curl udisks2 gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav gst-plugin-gtk libdvdnav libdvdread libdvdcss ffmpeg cdparanoia libcdio)
  MISSING=()
  for p in "${PKGS[@]}"; do pacman -Qq "$p" >/dev/null 2>&1 || pacman -T "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
  if [ ${#MISSING[@]} -gt 0 ]; then
    echo "Faltan: ${MISSING[*]}"
    sudo pacman -S --needed "${MISSING[@]}"
  fi
else
  echo "No veo pacman. Instalá a mano: Flask, numpy, python-mutagen, PyGObject, WebKitGTK 4.1, librsvg, curl, udisks2, plugins de GStreamer (good, bad, libav), ffmpeg y cdparanoia."
fi

# si está abierta la versión vieja, hay que cerrarla: si no, el menú vuelve a esa
pkill -f "$APP/flaco.py" 2>/dev/null && { echo "Cerré FLACo! Local para actualizarlo."; sleep 1; } || true

mkdir -p "$APP" "$(dirname "$BIN")" "$(dirname "$DESK")" "$(dirname "$ICON")"
# tus plugins pasan a addons (antes vivían dentro de la app)
ADD="$DATA/flaco-local/addons"; mkdir -p "$ADD"
for p in "$APP"/plugins/*; do
  [ -e "$p" ] || continue
  n="$(basename "$p")"
  if [ ! -e "$SRC/plugins/$n" ] && [ ! -e "$ADD/$n" ]; then mv "$p" "$ADD/"; fi
done
rm -rf "$APP/local" "$APP/flaco_core" "$APP/flaco_local" "$APP/plugins"
cp -r "$SRC/flaco.py" "$SRC/local" "$SRC/flaco_core" "$APP/"
cp -r "$SRC/plugins" "$APP/"
find "$APP" -name __pycache__ -type d -exec rm -rf {} +
cp "$SRC/local/icon.svg" "$ICON"
printf '#!/bin/sh\nexec /usr/bin/python3 "%s/flaco.py" "$@"\n' "$APP" > "$BIN"
chmod +x "$BIN"
install -m755 "$SRC/flaco-local-ctl" "$CTL"
cat > "$DESK" <<DESKTOP
[Desktop Entry]
Type=Application
Name=FLACo! Local
Comment=Tu música, en tu PC
Exec="$BIN"
Icon=$ICON
Categories=AudioVideo;Audio;Player;
StartupWMClass=flaco-local
Terminal=false
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$DESK")" >/dev/null 2>&1 || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
# widget de Plasma «FLACo! Media»: si lo tenés, se actualiza para que también maneje esta app
WID="$DATA/plasma/plasmoids/org.oron8.flacomedia"
if [ -d "$WID" ]; then
  OLD="$DATA/flaco-local/widget-anterior"
  if [ ! -d "$OLD" ]; then mkdir -p "$(dirname "$OLD")"; cp -r "$WID" "$OLD"; fi
  cp -r "$SRC/widget/org.oron8.flacomedia/." "$WID/"
  echo "Actualicé el widget FLACo! Media (copia del anterior en $OLD)."
fi

echo "Listo. Abrí «FLACo! Local» desde el menú, o corré: $BIN"
