#!/bin/bash
# Installed to /usr/local/sbin/reply-helper-update and run by a systemd timer (as root).
# Applies new commits on main; goes back to the old version if the app stops answering.
set -u
APP=${APP_DIR:-/opt/reply-helper}
STATE=${STATE_DIR:-/var/lib/reply-helper-update}
HEALTH=${HEALTH_URL:-http://127.0.0.1:8000/health}
SELF=${SELF_PATH:-/usr/local/sbin/reply-helper-update}
mkdir -p "$STATE"

# The "Update now" button: the app creates this flag, and the path unit below starts this script.
rm -f "$APP/data/update-requested"
UNITS=${UNIT_DIR:-/etc/systemd/system}
if [ ! -f "$UNITS/reply-helper-update.path" ]; then
    printf '[Unit]\nDescription=Update Reply Helper when asked\n\n[Path]\nPathExists=%s/data/update-requested\nUnit=reply-helper-update.service\n\n[Install]\nWantedBy=multi-user.target\n' "$APP" > "$UNITS/reply-helper-update.path" &&
    systemctl daemon-reload && systemctl enable --now reply-helper-update.path
fi
# Check GitHub every minute (older installs checked every 5).
TIMER="$UNITS/reply-helper-update.timer"
if grep -q '^OnUnitActiveSec=5min$' "$TIMER" 2>/dev/null; then
    sed -i 's/^OnUnitActiveSec=5min$/OnUnitActiveSec=1min\nAccuracySec=5s/' "$TIMER" &&
    systemctl daemon-reload && systemctl restart reply-helper-update.timer
fi
cd "$APP" || exit 1

git fetch -q origin main || exit 1
old=$(git rev-parse HEAD)
new=$(git rev-parse origin/main)
[ "$old" = "$new" ] && exit 0
[ "$new" = "$(cat "$STATE/bad" 2>/dev/null)" ] && exit 0   # this version already failed

apply() {
    local libs=same
    git diff --quiet HEAD "$1" -- requirements.txt || libs=changed
    git reset -q --hard "$1" &&
    { [ "$libs" = same ] || .venv/bin/pip install -q -r requirements.txt; } &&
    chmod -R a+rX app static &&
    systemctl restart reply-helper || return 1
    for _ in $(seq 1 60); do
        sleep 1
        curl -fs "$HEALTH" >/dev/null && return 0
    done
    return 1
}

if apply "$new"; then
    [ -f deploy/auto-update.sh ] && install -m 755 deploy/auto-update.sh "$SELF"
    echo "Updated to $new"
else
    echo "$new" > "$STATE/bad"
    echo "Update $new failed, going back to $old"
    apply "$old"
    exit 1
fi
