#!/usr/bin/env bash
# Starts a virtual display with noVNC access and runs the scraper as the
# owner of the mounted output directory, so result files belong to the host user.
set -euo pipefail

x_socket="/tmp/.X11-unix/X${DISPLAY#:}"
# A restarted container keeps the old X lock and socket; the PID in the lock is
# reused after the restart, so Xvfb would think it is already running.
rm -f "/tmp/.X${DISPLAY#:}-lock" "$x_socket"
Xvfb "$DISPLAY" -screen 0 1366x900x24 -ac -nolisten tcp 2>/dev/null &
for _ in $(seq 50); do
    [ -e "$x_socket" ] && break
    sleep 0.1
done
if [ ! -e "$x_socket" ]; then
    echo "Xvfb failed to start on $DISPLAY" >&2
    exit 1
fi

x11vnc -display "$DISPLAY" -forever -shared -nopw -quiet -rfbport 5900 >/dev/null 2>&1 &
websockify --web /usr/share/novnc 6080 localhost:5900 >/dev/null 2>&1 &
echo "Browser view: http://127.0.0.1:6080/vnc.html?autoconnect=1&resize=scale"

uid=$(stat -c %u /app/output)
gid=$(stat -c %g /app/output)
# A container killed mid-run leaves Chromium's lock tied to its old hostname.
rm -f /data/profile/SingletonLock /data/profile/SingletonCookie /data/profile/SingletonSocket
chown -R "$uid:$gid" /data/profile
export HOME=/tmp/home
mkdir -p "$HOME" && chown "$uid:$gid" "$HOME"

exec setpriv --reuid="$uid" --regid="$gid" --clear-groups \
    tiktok-scraper --profile-dir /data/profile "$@"
