# Tona

**Radio Without Boundaries** — a self-hosted web player for internet radio: M3U/PLS playlists, your own
folders and streams (HLS included), duplicate removal by link, track titles, server-side search with lazy
loading, personal favorites on every device that you can share, users and roles.

## Docker

    cp .env.example .env
    docker compose up -d --build
    docker compose logs tona      # password of the first administrator

Open http://localhost:8000. The password must be changed at the first sign-in.

### Upgrading from a version with the previous name

Stop the old containers first, in the old project folder: `docker compose down` (**without** `-v`).
Then start this version with the same `.env`. Library, users and favorites are kept; everyone signs in again.
If you set `DATA_VOLUME` before, keep it.

## HTTPS

Over plain HTTP passwords travel unencrypted, so use it only in a trusted network. For access from outside,
set `DOMAIN` in `.env` (DNS must point to the server, ports 80 and 443 open):

    docker compose -f compose.yaml -f compose.https.yaml up -d --build

### Own reverse proxy

Set in `.env`:

    COOKIE_SECURE=true
    FORWARDED_ALLOW_IPS=172.18.0.1

Use the address that `docker compose logs tona` shows for incoming requests (before this setting it is the
proxy). The proxy must send `X-Forwarded-For` and `X-Forwarded-Proto`. Do not use `*` while port 8000 is
reachable directly: clients could then fake their address and bypass the login limit.

## Roles

| Role          | Listen | Edit playlists and folders | Manage users |
|---------------|--------|----------------------------|--------------|
| Listener      | yes    | no                         | no           |
| Editor        | yes    | yes                        | no           |
| Administrator | yes    | yes                        | yes          |

Forgotten administrator password:

    docker compose exec tona python -m app.manage reset-password admin

## Adding a language

Copy `frontend/src/locales/en.json` to, for example, `es.json`, translate the values and rebuild.
The language appears in the menu automatically. The API returns a stable error `code` with an English
`detail`; the client translates by code.

## Security

- Passwords are stored as scrypt hashes; sessions use an HttpOnly, SameSite=Strict cookie (30 days).
- Login rate limit, CSRF protection, CSP and other security headers.
- Password change, reset and blocking end the user's sessions.
- Editors can reach addresses in the local network (for your own radio servers): give the role to trusted people.
- Without the proxy the browser loads streams directly from the station.

## Without Docker (Python 3.12+, Node.js 22+)

    cd frontend
    npm ci
    npm run build
    cd ../backend
    python -m venv .venv
    . .venv/bin/activate            # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn app.main:app --host 0.0.0.0 --port 8000

## Development

    cd backend  && pip install -r requirements-dev.txt && uvicorn app.main:app --reload
    cd frontend && npm run dev      # http://localhost:5173
    cd backend  && python -m pytest

Track titles appear only if the station sends ICY metadata. HLS is not proxied.
Installing as an app (PWA) needs HTTPS or localhost. One playlist holds up to 2000 stations.
