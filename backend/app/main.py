import asyncio
import hashlib
import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, icy, playlist, recordings, stream_info
from .config import Settings
from .db import Database
from .errors import AppError, FetchError
from .recorder import Recorder
from .net import USER_AGENT, check_url, fetch_bytes, open_url
from .store import Store

log = logging.getLogger("tona")
MAX_BODY = 5_000_000
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; media-src 'self' blob: http: https:; "
        "connect-src 'self' http: https:; worker-src 'self' blob:; font-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
MAX_PLAYLIST = 2_000_000
MAX_LOGO = 1_000_000
LOGO_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/x-icon", "image/vnd.microsoft.icon"}


class Shares(BaseModel):
    everyone: bool = False
    users: list[int] = Field(default_factory=list, max_length=1000)


class NewSource(BaseModel):
    type: Literal["playlist", "stream", "folder"]
    name: str = Field("", max_length=100)
    url: str = Field("", max_length=2000)
    content: str = Field("", max_length=MAX_PLAYLIST)  # uploaded playlist file
    folder: str = Field("", max_length=32)  # where to put a stream


def public(source: dict) -> dict:
    """Source without its stations; rev changes whenever the list does."""
    stations = source["stations"]
    summary = {k: v for k, v in source.items() if k not in ("stations", "updated")}
    rev = hashlib.sha1(json.dumps(stations, sort_keys=True).encode()).hexdigest()[:12]
    return {**summary, "count": len(stations), "rev": rev}


def public_station(station: dict, source_id: str) -> dict:
    return {**station, "logo": bool(station["logo"]), "source": source_id}


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()

    async def load_playlist(url: str) -> list[dict]:
        data, _ = await fetch_bytes(app.state.http, url, cfg.allow_loopback, MAX_PLAYLIST)
        stations = playlist.parse(playlist.decode(data), url)
        if not stations:
            raise FetchError("empty_playlist")
        return stations

    async def refresh(source: dict) -> None:
        store: Store = app.state.store
        try:
            stations = await load_playlist(source["url"])
        except FetchError as exc:
            source["error"] = exc.info()  # the last good list stays
        else:
            store.set_stations(source, stations)
        if store.get(source["id"]) is source:  # not deleted meanwhile
            store.save()

    async def refresh_loop() -> None:
        while True:
            for source in list(app.state.store.sources):
                if source["type"] == "playlist" and source["url"]:
                    try:
                        await refresh(source)
                    except Exception:
                        log.exception("Refresh failed: %s", source["name"])
            await asyncio.sleep(cfg.refresh_minutes * 60)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = app.state.store = Store(cfg.data_dir)
        app.state.db = Database(cfg.data_dir)
        auth.bootstrap(app.state.db, cfg)
        app.state.titles = {}
        app.state.logos = {}
        app.state.http = httpx.AsyncClient(
            timeout=httpx.Timeout(10, read=30),
            headers={"User-Agent": USER_AGENT},
            limits=httpx.Limits(max_connections=200),
        )
        if store.is_new and cfg.default_playlist_url:
            source = store.add("playlist", "My radio", cfg.default_playlist_url, [])
            source["error"] = AppError("not_loaded").info()
        app.state.cfg = cfg
        recorder = app.state.recorder = Recorder(cfg, app.state.db, app.state.http)
        recorder.start()
        task = asyncio.create_task(refresh_loop())
        yield
        task.cancel()
        await recorder.close()
        await app.state.http.aclose()
        app.state.db.close()

    app = FastAPI(title="Tona", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    api = APIRouter(prefix="/api", dependencies=[Depends(auth.csrf)])
    signed_in = [Depends(auth.active_user)]
    can_edit = [Depends(auth.editor)]

    @app.middleware("http")
    async def security(request: Request, call_next):
        length = request.headers.get("content-length", "0")
        if "transfer-encoding" in request.headers:
            response = JSONResponse(AppError("length_required").payload(), status_code=411)
        elif not length.isdigit() or int(length) > MAX_BODY:
            response = JSONResponse(AppError("body_too_large").payload(), status_code=413)
        else:
            response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    def station(station_id: str) -> dict:
        found = app.state.store.index.get(station_id)
        if not found:
            raise AppError("station_not_found", 404)
        return found

    def source_or_404(source_id: str) -> dict:
        found = app.state.store.get(source_id)
        if not found:
            raise AppError("source_not_found", 404)
        return found

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(exc.payload(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, exc: RequestValidationError):
        return JSONResponse(AppError("invalid_request").payload(), status_code=422)

    @app.get("/api/health")
    async def health():
        return {"status": "ok"}

    @api.get("/library")
    async def library(user: dict = Depends(auth.active_user)):
        return {
            "readOnly": user["role"] == "listener",
            "proxy": cfg.proxy_streams,
            "sources": [visible(public(s), user) for s in app.state.store.sources],
            "favorites": app.state.db.favorites(user["id"]),
            "shared": visible_shares(user["id"]),
        }

    def visible(summary: dict, user: dict) -> dict:
        """Listeners never get playlist links (they may carry a token) or the server name inside errors."""
        if user["role"] != "listener":
            return summary
        error = summary["error"]
        return {**summary, "url": "", "error": {"code": "fetch_failed", "params": {}} if error else ""}

    def visible_shares(viewer_id: int) -> list[dict]:
        hidden = app.state.db.hidden_shares(viewer_id)
        return [shared_summary(o) for o in app.state.db.shared_with(viewer_id) if o["id"] not in hidden]

    def shared_summary(owner: dict) -> dict:
        ids = sorted(i for i in app.state.db.favorites(owner["id"]) if i in app.state.store.index)
        return {**owner, "count": len(ids), "rev": hashlib.sha1("".join(ids).encode()).hexdigest()[:12]}

    def shared_favorites(owner_id: int, viewer: dict) -> list[str]:
        if all(owner["id"] != owner_id for owner in app.state.db.shared_with(viewer["id"])):
            raise AppError("not_shared", 403)
        return app.state.db.favorites(owner_id)

    @api.get("/people")
    async def people(user: dict = Depends(auth.active_user)):
        others = [u for u in app.state.db.users() if u["active"] and u["id"] != user["id"]]
        return [{"id": u["id"], "username": u["username"]} for u in others]

    @api.get("/shares")
    async def shares(user: dict = Depends(auth.active_user)):
        return app.state.db.shares(user["id"])

    @api.put("/shares", status_code=204)
    async def set_shares(body: Shares, user: dict = Depends(auth.active_user)):
        app.state.db.set_shares(user["id"], body.everyone, body.users)

    @api.post("/favorites/copy/{owner_id}", status_code=204)
    async def copy_favorites(owner_id: int, user: dict = Depends(auth.active_user)):
        for station_id in shared_favorites(owner_id, user):
            if station_id in app.state.store.index:
                app.state.db.set_favorite(user["id"], station_id, True)
        app.state.db.hide_share(user["id"], owner_id)  # added: no need to list it any more

    @api.delete("/favorites", status_code=204)
    async def clear_favorites(user: dict = Depends(auth.active_user)):
        app.state.db.clear_favorites(user["id"])

    @api.get("/stations")
    async def stations(
        source: str = "",
        favorites: bool = False,
        favorites_of: int = 0,
        q: str = Query("", max_length=100),
        group: str = Query("", max_length=500),
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=500),
        user: dict = Depends(auth.active_user),
    ):
        sources = [source_or_404(source)] if source else app.state.store.sources
        rows = [(s, src["id"]) for src in sources for s in src["stations"]]
        if favorites:
            saved = set(app.state.db.favorites(user["id"]))
            rows = [r for r in rows if r[0]["id"] in saved]
        if favorites_of:
            shared = set(shared_favorites(favorites_of, user))
            rows = [r for r in rows if r[0]["id"] in shared]
        result = {}
        if offset == 0:  # the group list of the whole view, before filtering
            result["groups"] = sorted({s["group"] for s, _ in rows if s["group"]})
        needle = q.strip().casefold()
        if group:
            rows = [r for r in rows if r[0]["group"] == group]
        if needle:
            rows = [r for r in rows if needle in f"{r[0]['name']} {r[0]['group']}".casefold()]
        items = [public_station(s, source_id) for s, source_id in rows[offset:offset + limit]]
        return {**result, "total": len(rows), "items": items}

    @api.get("/stations/{station_id}", dependencies=signed_in)
    async def one_station(station_id: str):
        found = station(station_id)
        owner = next(s["id"] for s in app.state.store.sources if any(x["id"] == station_id for x in s["stations"]))
        return public_station(found, owner)

    @api.put("/favorites/{station_id}", status_code=204)
    async def add_favorite(station_id: str, user: dict = Depends(auth.active_user)):
        station(station_id)  # only existing stations can be saved
        app.state.db.set_favorite(user["id"], station_id, True)

    @api.delete("/favorites/{station_id}", status_code=204)
    async def remove_favorite(station_id: str, user: dict = Depends(auth.active_user)):
        app.state.db.set_favorite(user["id"], station_id, False)

    @api.post("/sources", status_code=201, dependencies=can_edit)
    async def add_source(body: NewSource):
        url, name = body.url.strip(), body.name.strip()
        store: Store = app.state.store
        if body.type == "folder":
            if not name:
                raise AppError("folder_name_required", 422)
            if any(s["type"] == "folder" and s["name"].casefold() == name.casefold() for s in store.sources):
                raise AppError("folder_exists", 409)
            return public(store.add("folder", name, "", []))
        if body.type == "stream":
            await check_url(url, cfg.allow_loopback)
            if urlsplit(url).path.lower().endswith((".m3u", ".pls")):
                first = (await load_playlist(url))[0]
                stations, name = [first], name or first["name"]
            else:
                name = name or urlsplit(url).hostname
                stations = [{"url": url, "name": name, "logo": "", "group": ""}]
        elif body.content:
            url = ""
            stations = playlist.parse(body.content)
            if not stations:
                raise FetchError("empty_file")
            name = name or "Playlist from file"
        else:
            stations = await load_playlist(url)
            name = name or urlsplit(url).path.rsplit("/", 1)[-1] or urlsplit(url).hostname
        if body.type == "stream" and body.folder:
            folder = source_or_404(body.folder)  # looked up after all network waits
            if folder["type"] != "folder":
                raise AppError("not_folder", 400)
            store.add_station(folder, stations[0])
            return public(folder)
        return public(store.add(body.type, name, url, stations))

    @api.delete("/sources/{source_id}/stations/{station_id}", status_code=204, dependencies=can_edit)
    async def delete_station(source_id: str, station_id: str):
        source = source_or_404(source_id)
        if source["type"] != "folder":
            raise AppError("folder_only_delete", 400)
        app.state.store.remove_station(source, station_id)

    @api.post("/sources/{source_id}/refresh", dependencies=can_edit)
    async def refresh_source(source_id: str):
        source = source_or_404(source_id)
        if source["type"] != "playlist" or not source["url"]:
            raise AppError("cannot_refresh", 400)
        await refresh(source)
        return public(source)

    @api.delete("/sources/{source_id}", status_code=204, dependencies=can_edit)
    async def delete_source(source_id: str):
        source_or_404(source_id)
        app.state.store.remove(source_id)

    @api.get("/stations/{station_id}/title", dependencies=signed_in)
    async def title(station_id: str):
        url = station(station_id)["url"]
        cached_at, task = app.state.titles.get(url, (0, None))
        if task is None or time.monotonic() - cached_at > 10:  # one upstream request for all listeners
            task = asyncio.create_task(icy.read_title(app.state.http, url, cfg.allow_loopback))
            app.state.titles[url] = (time.monotonic(), task)
        return {"title": await asyncio.shield(task)}

    @api.get("/stations/{station_id}/info", dependencies=signed_in)
    async def info(station_id: str):
        return await stream_info.read_info(app.state.http, station(station_id)["url"], cfg.allow_loopback)

    @api.get("/stations/{station_id}/logo", dependencies=signed_in)
    async def logo(station_id: str):
        url = station(station_id)["logo"]
        if not url:
            raise AppError("station_not_found", 404)
        cache = app.state.logos
        if url not in cache:
            data, content_type = await fetch_bytes(app.state.http, url, cfg.allow_loopback, MAX_LOGO)
            content_type = content_type.split(";")[0].strip().lower()
            if content_type not in LOGO_TYPES:
                raise AppError("not_image", 415)
            if len(cache) >= 200:
                cache.pop(next(iter(cache)))
            cache[url] = (data, content_type)
        data, content_type = cache[url]
        headers = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}
        return Response(data, media_type=content_type, headers=headers)

    @api.get("/stations/{station_id}/stream", dependencies=signed_in)
    async def stream(station_id: str, request: Request):
        url = station(station_id)["url"]
        if not cfg.proxy_streams:
            raise AppError("proxy_disabled", 403)
        context = open_url(app.state.http, url, cfg.allow_loopback)
        upstream = await context.__aenter__()
        content_type = upstream.headers.get("content-type", "audio/mpeg")
        if not content_type.lower().startswith(("audio/", "video/", "application/ogg", "application/octet-stream")):
            await context.__aexit__(None, None, None)
            raise AppError("not_audio", 415)

        async def body():
            checked = time.monotonic()
            try:
                async for chunk in upstream.aiter_raw():
                    if time.monotonic() - checked > 30:  # stop after logout or blocking
                        auth.current_user(request)
                        checked = time.monotonic()
                    yield chunk
            except (httpx.HTTPError, AppError):
                return
            finally:
                await context.__aexit__(None, None, None)

        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        return StreamingResponse(body(), media_type=content_type, headers=headers)

    app.include_router(api)
    app.include_router(recordings.build_router())
    app.include_router(auth.build_router(cfg))

    if cfg.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=cfg.static_dir, html=True), name="static")
    return app


app = create_app()
