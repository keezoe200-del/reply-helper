# Reply Helper

A private, mobile-friendly web app with three tabs: reply suggestions (with screenshot OCR),
image generation, and GIF search.

## Structure

    app/main.py        routes, password gate, OCR
    app/providers.py   AI reply + image calls (edit this to change provider)
    app/config.py      loads .env
    static/            frontend (HTML, CSS, JS, icons, manifest)
    deploy/            systemd service and Caddy config
    tests/             smoke tests

## Run locally

Needs Python 3.10+ and Tesseract (`brew install tesseract` on Mac,
`sudo apt install tesseract-ocr` on Ubuntu; on Windows install Tesseract and add it to PATH).

    python3 -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env             # then edit it
    uvicorn app.main:app --reload

Open http://localhost:8000 and sign in with APP_USERNAME / APP_PASSCODE.

## Screen endpoint (used by the Android button)

`POST /api/screen` with form fields `file`, `style`, and optionally `contact_name`, `confirm_new`.
Returns `ok` with a reply, `confirm_contact` for a new name, or `need_name`. Your AI model must
accept images. `GET /api/contacts` and `DELETE /api/contacts/{id}` manage memory.

## Screen recordings

In the Memory tab, upload a recording of you scrolling slowly through one chat (needs `ffmpeg`,
100 MB max). Up to 30 frames are read, and each one is an AI call.

## Android floating button

See `android/README.md`.

## Settings (.env)

| Variable | What it is |
| --- | --- |
| APP_USERNAME, APP_PASSCODE | Browser password prompt. Blank passcode turns it off (not recommended). |
| AI_API_URL | Full chat completions URL, usually ending in `/chat/completions` |
| AI_API_KEY, AI_MODEL | Key and model name for replies |
| IMAGE_API_URL | Full image generation URL, usually ending in `/images/generations` |
| IMAGE_API_KEY, IMAGE_MODEL | Key and model name for images |
| GIPHY_API_KEY, GIPHY_RATING | From developers.giphy.com |

Both AI slots expect an OpenAI-style request and response, sent with `Authorization: Bearer <key>`.
For anything else, edit `app/providers.py`. Each provider has its own content rules, which may
limit some styles (for example, Flirty).

### About the Giphy key

Giphy's developer docs require search requests to come from the browser, not through your server.
So this key (only this one) is sent to the signed-in browser. A beta key is limited to about
100 searches per hour. Check Giphy's current terms and attribution rules if you ever share the app.

## Deploy to a DigitalOcean droplet

1. Create an Ubuntu 24.04 droplet (the smallest size with 1 GB RAM is a sensible start) with your SSH key.
2. Point a domain or subdomain's **A record** at the droplet's IP. HTTPS needs a domain, and you
   want HTTPS: without it the password and messages travel unencrypted.
3. From your computer, in the folder that contains `reply-helper`:

       scp -r reply-helper root@YOUR_DROPLET_IP:/opt/

4. SSH in (`ssh root@YOUR_DROPLET_IP`) and run:

       apt update && apt install -y python3-venv tesseract-ocr ffmpeg caddy
       useradd --system --no-create-home replyhelper
       cd /opt/reply-helper
       rm -rf .venv
       python3 -m venv .venv
       .venv/bin/pip install -r requirements.txt
       cp -n .env.example .env
       nano .env                      # set a real passcode and your keys
       chown root:replyhelper .env && chmod 640 .env
       chmod -R a+rX app static
       mkdir -p data && chown replyhelper data && chmod 700 data

5. Start the app:

       cp deploy/reply-helper.service /etc/systemd/system/
       systemctl daemon-reload
       systemctl enable --now reply-helper
       curl http://127.0.0.1:8000/health      # should print {"ok":true}

6. Turn on HTTPS:

       cp deploy/Caddyfile /etc/caddy/Caddyfile
       nano /etc/caddy/Caddyfile      # put in your domain
       systemctl reload caddy

7. Firewall:

       ufw allow OpenSSH
       ufw allow 80
       ufw allow 443
       ufw --force enable

Visit `https://your-domain`.

### Add to home screen

- **iPhone (Safari):** Share button, then *Add to Home Screen*.
- **Android (Chrome):** menu, then *Add to Home screen*.

The home screen version may ask for the password again.

## Automatic updates

Run once on the server: `cd /opt/reply-helper && git pull && bash deploy/setup-auto-update.sh`.
New commits on `main` then go live within about 5 minutes, so protect your GitHub account.

## Maintenance

- After editing `.env` or code: `systemctl restart reply-helper`
- Logs: `journalctl -u reply-helper -f`
- System updates: `apt update && apt upgrade`

## Privacy

Messages read through `/api/screen` are saved per contact in `data/memory.db` (not encrypted)
until you delete that contact. Screenshots and image prompts aren't saved. Screenshots, messages
and prompts are sent to whichever AI provider you connect, so check its data policy.

## Tests

    pip install pytest
    pytest
