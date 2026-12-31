#!/bin/bash
# Makes the phone app's signing key on your own server. Nothing is uploaded anywhere.
set -eu
umask 077
cd ~
while true; do
    read -rsp 'Make up a signing password (16+ letters and numbers, hidden): ' PW; echo
    [[ $PW =~ ^[A-Za-z0-9]{16,}$ ]] || { echo 'Use 16 or more letters and numbers only.'; continue; }
    read -rsp 'Type it again: ' AGAIN; echo
    [ "$PW" = "$AGAIN" ] && break
    echo "Those didn't match."
done
openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 10000 -subj /CN=ReplyButton 2>/dev/null
openssl pkcs12 -export -inkey k.pem -in c.pem -name reply -passout "pass:$PW" -out release.p12
rm k.pem c.pem
clear
echo 'Copy everything below into the KEYSTORE_BASE64 secret, including any = at the end:'
base64 release.p12
