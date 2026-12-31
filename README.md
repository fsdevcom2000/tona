[English](README.md) | [Русский](README.ru.md)
<table>
  <tr>
    <td valign="top">
      <h1>Tona</h1>
      <p><strong>Radio Without Boundaries</strong> - a self-hosted web player for internet radio. Supports M3U/PLS playlists, custom folders and streams (including HLS), duplicate removal by stream URL, track titles, server-side search with lazy loading, synchronized personal favorites, sharing, user roles, and on-demand or scheduled radio recording in OGG (Opus) format.</p>
    </td>
    <td align="right" valign="top">
      <img src="frontend/public/icon-192.png" alt="Tona" width="96">
    </td>
  </tr>
</table>
<img width="1344" height="729" alt="screenshot" src="https://github.com/user-attachments/assets/d5f9f3b5-cf1f-4e4f-8969-c3eee2baebb3" />


## Features

- Import M3U and PLS playlists.
- Organize stations into custom folders.
- Add and manage individual radio streams, including HLS.
- Automatically remove duplicate stations by stream URL.
- Display track titles using ICY metadata.
- Record radio stations on demand or schedule recordings in advance.
- Save recordings in OGG format using the Opus audio codec.
- Server-side station search with lazy loading.
- Personal favorites synchronized across devices.
- Share favorites with other users.
- User management with role-based access control.
- Multilingual interface.
- Installable Progressive Web App (PWA).
## Installation (Docker)

```bash
cp env.example .env
docker compose up -d --build
docker compose logs tona      # password of the first administrator
```

Open http://localhost:8000.

The administrator must change the password at the first sign-in.
## HTTPS

Without HTTPS, credentials and session cookies are transmitted without transport encryption. Use plain HTTP only in trusted networks.

For external access, set `DOMAIN` in `.env`. DNS must point to your server, and ports 80 and 443 must be open.

```bash
docker compose -f compose.yaml -f compose.https.yaml up -d --build
```
### Own reverse proxy

If you use your own reverse proxy, set the following variables in `.env`:

```env
COOKIE_SECURE=true
FORWARDED_ALLOW_IPS=172.18.0.1
```

Use the IP address shown in `docker compose logs tona` for incoming requests (before this setting, it should be the proxy address).

The proxy must send the following headers:

- `X-Forwarded-For`
- `X-Forwarded-Proto`
Do not use `*` for `FORWARDED_ALLOW_IPS` while port 8000 is directly accessible. Otherwise, clients could spoof their IP addresses and bypass the login rate limit.
## Environment variables
| Variable | Default | Description |
|---|---|---|
| `PORT` | `8000` | Port the application listens on |
| `ADMIN_USERNAME` | `admin` | First administrator username (created only when no users exist) |
| `ADMIN_PASSWORD` | *(empty)* | Administrator password. If empty, a random password is generated and printed to the log |
| `COOKIE_SECURE` | `false` | Set to `true` when the application is accessed exclusively over HTTPS |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | IP address of your reverse proxy as seen from the container |
| `DOMAIN` | *(empty)* | Domain used by `compose.https.yaml` |
| `DEFAULT_PLAYLIST_URL` | *(empty)* | Optional playlist imported on the first start |
| `REFRESH_MINUTES` | `30` | Playlist refresh interval in minutes |
| `PROXY_STREAMS` | `true` | Enable or disable stream proxying |
| `RECORD_MAX_MINUTES` | `120` | Maximum duration of a single recording, in minutes (up to 120) |
| `RECORD_QUOTA_MB` | `1024` | Recording storage quota per user, in MB |
| `RECORD_KEEP_DAYS` | `7` | Number of days recordings are kept |
| `RECORD_MAX_CONCURRENT` | `4` | Maximum number of recordings running simultaneously on the server |
| `USER_MAX_PLAYLISTS` | `20` | Maximum number of playlists a user can create |
| `USER_MAX_STATIONS` | `5000` | Maximum number of stations per user |

## Roles

| Role | Listen | Edit playlists and folders | Manage users |
|---|---|---|---|
| Listener | Yes | Yes (personal) | No |
| Editor | Yes | Yes (common, personal) | No |
| Administrator | Yes | Yes (common, personal) | Yes |

### Reset administrator password

If you forget the administrator password, reset it using:

```bash
docker compose exec tona python -m app.manage reset-password admin
```
## Security

- Passwords are stored as scrypt hashes.
- Sessions use an HttpOnly, SameSite=Strict cookie with a 30-day lifetime.
- Login rate limiting, CSRF protection, CSP, and additional security headers.
- Password changes, resets, and account blocking invalidate existing sessions.
- Editors can access addresses on the local network to support your own radio servers. Grant this role only to trusted users.
- Without stream proxying, the browser connects directly to the radio station.
## Adding a language

1. Copy `frontend/src/locales/en.json` to a new file, for example `es.json`.
2. Translate the values while keeping the JSON keys unchanged.
3. Rebuild the application.

The new language appears in the language menu automatically.

The API returns stable error `code` values with English `detail` messages. The client translates errors using their codes.
## Languages

Built-in interface languages:
| Language | File | Status |
|---|---|---|
| English (default) | `en.json` | Native |
| Deutsch | `de.json` | Machine-translated |
| Español | `es.json` | Machine-translated |
| Français | `fr.json` | Machine-translated |
| Italiano | `it.json` | Machine-translated |
| 日本語 | `ja.json` | Machine-translated |
| 한국어 | `ko.json` | Machine-translated |
| Nederlands | `nl.json` | Machine-translated |
| Polski | `pl.json` | Machine-translated |
| Português (Brasil) | `pt-BR.json` | Machine-translated |
| Русский | `ru.json` | Machine-translated |
| Türkçe | `tr.json` | Machine-translated |
| 简体中文 | `zh-CN.json` | Machine-translated |
> **Note:** English is the source and default language. Other translations are provided for convenience and may contain inaccuracies.
## Installation without Docker

Requirements: Python 3.12+ and Node.js 22+.

```bash
cd frontend
npm ci
npm run build

cd ../backend
python -m venv .venv

# Linux
. .venv/bin/activate

# Windows
.venv\Scripts\activate

pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
## Limitations and notes

- Track titles are displayed only when the radio station provides ICY metadata.
- HLS streams are played directly by the browser and are not routed through the server-side stream proxy.
- Installing Tona as a PWA requires HTTPS or localhost.
- Each playlist supports up to 2,000 stations.


## Dependencies / Third-party software

This project's source code is distributed under the MIT License. At build time, the Docker image installs the following third-party software, which is **not** part of this repository:

- **FFmpeg** - used for audio encoding (Opus, MP3). Installed from the Debian repositories during `docker build`. FFmpeg is licensed under the LGPL v2.1+ / GPL v2+ (depending on build configuration). Source code: https://ffmpeg.org/download.html
- **LAME / libmp3lame** - MP3 encoder used by FFmpeg. Licensed under the LGPL. Source code: https://lame.sourceforge.io/

These components are installed at build time and are not redistributed by this repository. If you build and redistribute a Docker image containing them, you are responsible for complying with their respective licenses (including providing source code or a written offer to provide it, as required by the LGPL/GPL).

## License

Tona is licensed under the [MIT License](LICENSE).

Copyright © 2026 fsdevcom2000.
