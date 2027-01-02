#!/bin/bash
# Run once on the server, as root: sets a passcode if there is none, then turns on auto-updates.
set -eu
cd /opt/reply-helper

current=$(sed -n 's/^APP_PASSCODE=//p' .env | tail -n 1)
if [ ${#current} -lt 12 ] || [[ $current == change-me* ]]; then
    while true; do
        read -rsp 'Choose an app passcode (12+ letters and numbers, typing stays hidden): ' P; echo
        [[ $P =~ ^[A-Za-z0-9]{12,}$ ]] && break
        echo 'Use at least 12 letters and numbers only.'
    done
    sed -i '/^APP_PASSCODE=/d' .env
    printf '\nAPP_PASSCODE=%s\n' "$P" >> .env
    unset P
    systemctl restart reply-helper
    echo 'App is now locked.'
fi

install -m 755 deploy/auto-update.sh /usr/local/sbin/reply-helper-update
cat > /etc/systemd/system/reply-helper-update.service <<'UNIT'
[Unit]
Description=Update Reply Helper from GitHub
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/reply-helper-update
UNIT
cat > /etc/systemd/system/reply-helper-update.timer <<'UNIT'
[Unit]
Description=Check for Reply Helper updates

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now reply-helper-update.timer
echo 'ALL DONE: updates are now automatic.'
