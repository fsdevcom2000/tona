[English](README.md) | [Русский](README.ru.md)

<table>
  <tr>
    <td valign="top">
      <h1>Tona</h1>
      <p><strong>Radio Without Boundaries</strong> — a self-hosted web player for internet radio: M3U/PLS playlists, your own folders and streams (HLS included), duplicate removal by link, track titles, server-side search with lazy loading, personal favorites on every device that you can share, users and roles.</p>
    </td>
    <td align="right" valign="top">
      <img src="frontend/public/icon-192.png" alt="Tona" width="96">
    </td>
  </tr>
</table>

<img width="1344" height="728" alt="screenshot" src="https://github.com/user-attachments/assets/ebc6e7c9-fc34-4872-b296-cef3bcbf5bf2" />

## Docker

    cp env.example .env
    docker compose up -d --build
    docker compose logs tona      # password of the first administrator

Open http://localhost:8000. The password must be changed at the first sign-in.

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

## Environment variables

| Variable | Value | Description |
|---|---|---|
| `PORT` | `8000` | Port the app listens on |
| `ADMIN_USERNAME` | `admin` | First administrator username (created only while there are no users) |
| `ADMIN_PASSWORD` | *(empty)* | Administrator password. With an empty password a random one is generated and printed to the log |
| `COOKIE_SECURE` | `false` | `true` if the site is opened over HTTPS only |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP of your own reverse proxy as the container sees it (see "Own reverse proxy" in README) |
| `DOMAIN` | *(empty)* | Domain for `compose.https.yaml` |
| `DEFAULT_PLAYLIST_URL` | *(empty)* | Playlist added on the very first start (optional) |
| `REFRESH_MINUTES` | `30` | Refresh interval (in minutes) |
| `PROXY_STREAMS` | `true` | Proxy streams |

## Languages

Built-in UI languages:

| Language | File | Status |
|---|---|---|
| English (default) | `en.json` | native |
| Deutsch | `de.json` | machine-translated |
| Español | `es.json` | machine-translated |
| Français | `fr.json` | machine-translated |
| Italiano | `it.json` | machine-translated |
| 日本語 | `ja.json` | machine-translated |
| 한국어 | `ko.json` | machine-translated |
| Nederlands | `nl.json` | machine-translated |
| Polski | `pl.json` | machine-translated |
| Português (Brasil) | `pt-BR.json` | machine-translated |
| Русский | `ru.json` | machine-translated |
| Türkçe | `tr.json` | machine-translated |
| 简体中文 | `zh-CN.json` | machine-translated |

> **Note:** English is the source and default language. All other translations were produced with **Google Translate** and may contain inaccuracies - corrections and improvements are welcome via pull requests.

Track titles appear only if the station sends ICY metadata. HLS is not proxied.
Installing as an app (PWA) needs HTTPS or localhost. One playlist holds up to 2000 stations.
