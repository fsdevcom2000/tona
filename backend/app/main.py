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

from . import access, auth, icy, playlist, recordings, stream_info
from .config import Settings
from .db import Database
from .errors import AppError, FetchError
from .recorder import Recorder
from .net import PUBLIC_ONLY, check_url, fetch_bytes, make_client, open_url
from .store import Store, dedupe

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
    shared: bool | None = None  # visible to everyone; by default yes for editors, never for listeners


def public(source: dict) -> dict:
    """Source without its stations; rev changes whenever the list does."""
    stations = source["stations"]
    summary = {k: v for k, v in source.items() if k not in ("stations", "updated", "owner")}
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

    def check_station_limit(owner: int, adding: int, replacing: str = "") -> None:
        held = sum(len(s["stations"]) for s in app.state.store.sources if s.get("owner") == owner and s["id"] != replacing)
        if held + adding > cfg.user_max_stations:
            raise AppError("too_many_stations", 409, limit=cfg.user_max_stations)

    async def refresh(source: dict) -> None:
        store: Store = app.state.store
        token = PUBLIC_ONLY.set(access.restricted(source, app.state.db))
        try:
            stations = await load_playlist(source["url"])
            if source.get("owner") is not None:
                check_station_limit(source["owner"], min(len(dedupe(stations)), playlist.MAX_STATIONS), source["id"])
        except AppError as exc:
            source["error"] = exc.info()  # the last good list stays
        else:
            store.set_stations(source, stations)
        finally:
            PUBLIC_ONLY.reset(token)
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
        app.state.http = make_client(cfg.allow_loopback, timeout=httpx.Timeout(10, read=30))
        if store.is_new and cfg.default_playlist_url:
            source = store.add("playlist", "My radio", cfg.default_playlist_url, [])
            source["error"] = AppError("not_loaded").info()
        known = {u["id"] for u in app.state.db.users()}
        for source in list(store.sources):  # left over from deleted users
            if source.get("owner") is not None and source["owner"] not in known:
                store.remove(source["id"])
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

    def station_for(station_id: str, user: dict) -> tuple[dict, dict]:
        """The station, and from here on the address rules of its source apply to this request."""
        station, source = access.station_for(app.state.store, app.state.db, station_id, user)
        PUBLIC_ONLY.set(access.restricted(source, app.state.db))
        return station, source

    def source_for(source_id: str, user: dict, edit: bool = False) -> dict:
        found = app.state.store.get(source_id)
        if not found or not access.can_see(found, user):
            raise AppError("source_not_found", 404)
        if edit and not access.can_edit(found, user):
            raise AppError("forbidden", 403)
        return found

    def describe(source: dict, user: dict, hidden: set[str]) -> dict:
        """Only who may change a source gets its link and the details of its errors."""
        editable = access.can_edit(source, user)
        summary = public(source)
        if not editable:
            summary["url"] = ""
            summary["error"] = {"code": "fetch_failed", "params": {}} if summary["error"] else ""
        mine = source.get("owner") == user["id"]
        return {**summary, "mine": mine, "editable": editable, "hidden": not mine and source["id"] in hidden}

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
        hidden = app.state.db.hidden_sources(user["id"])
        return {
            "readOnly": user["role"] == "listener",
            "proxy": cfg.proxy_streams,
            "sources": [
                describe(s, user, hidden) for s in app.state.store.sources if access.can_see(s, user)
            ],
            "favorites": app.state.db.favorites(user["id"]),
            "shared": visible_shares(user["id"]),
            "hiddenShares": [
                o for o in app.state.db.shared_with(user["id"]) if o["id"] in app.state.db.hidden_shares(user["id"])
            ],
        }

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

    @api.put("/shares/hidden/{owner_id}", status_code=204)
    async def hide_shared(owner_id: int, user: dict = Depends(auth.active_user)):
        shared_favorites(owner_id, user)  # only what is really shared with this user
        app.state.db.hide_share(user["id"], owner_id)

    @api.delete("/shares/hidden/{owner_id}", status_code=204)
    async def show_shared(owner_id: int, user: dict = Depends(auth.active_user)):
        app.state.db.unhide_share(user["id"], owner_id)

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
        everything = app.state.store.sources
        if source:
            sources = [source_for(source, user)]
        elif favorites_of:  # includes the owner's personal stations that are among the favorites
            sources = everything
        else:  # hidden playlists stay out of "all stations", but favorites are kept
            hidden = set() if favorites else app.state.db.hidden_sources(user["id"])
            sources = [s for s in everything if access.can_see(s, user) and (s.get("owner") or s["id"] not in hidden)]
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

    @api.get("/stations/{station_id}")
    async def one_station(station_id: str, user: dict = Depends(auth.active_user)):
        station, source = station_for(station_id, user)
        return public_station(station, source["id"])

    @api.put("/favorites/{station_id}", status_code=204)
    async def add_favorite(station_id: str, user: dict = Depends(auth.active_user)):
        station_for(station_id, user)  # only stations this user can see
        app.state.db.set_favorite(user["id"], station_id, True)

    @api.delete("/favorites/{station_id}", status_code=204)
    async def remove_favorite(station_id: str, user: dict = Depends(auth.active_user)):
        app.state.db.set_favorite(user["id"], station_id, False)

    @api.post("/sources", status_code=201)
    async def add_source(body: NewSource, user: dict = Depends(auth.active_user)):
        url, name = body.url.strip(), body.name.strip()
        store: Store = app.state.store

        def owner_of_new() -> int | None:
            common = access.is_editor(user) if body.shared is None else body.shared
            if common and not access.is_editor(user):
                raise AppError("forbidden", 403)
            return None if common else user["id"]

        def check_count(owner: int | None) -> None:
            mine = sum(1 for s in store.sources if s.get("owner") == owner)
            if owner is not None and mine >= cfg.user_max_playlists:
                raise AppError("too_many_sources", 409, limit=cfg.user_max_playlists)

        def target_folder() -> dict:
            folder = source_for(body.folder, user, edit=True)
            if folder["type"] != "folder":
                raise AppError("not_folder", 400)
            return folder

        into_folder = body.type == "stream" and bool(body.folder)
        owner = target_folder().get("owner") if into_folder else owner_of_new()
        if not into_folder:
            check_count(owner)  # before any network work
        PUBLIC_ONLY.set(not access.is_editor(user))

        if body.type == "folder":
            if not name:
                raise AppError("folder_name_required", 422)
            if any(s["type"] == "folder" and s.get("owner") == owner and s["name"].casefold() == name.casefold()
                   for s in store.sources):
                raise AppError("folder_exists", 409)
            return describe(store.add("folder", name, "", [], owner), user, set())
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
        # Everything below runs without waiting, so the limits cannot be raced past.
        if owner is not None:
            check_station_limit(owner, min(len(dedupe(stations)), playlist.MAX_STATIONS))
        if into_folder:
            folder = target_folder()  # it may have been deleted during the network waits
            store.add_station(folder, stations[0])
            return describe(folder, user, set())
        check_count(owner)
        return describe(store.add(body.type, name, url, stations, owner), user, set())

    @api.delete("/sources/{source_id}/stations/{station_id}", status_code=204)
    async def delete_station(source_id: str, station_id: str, user: dict = Depends(auth.active_user)):
        source = source_for(source_id, user, edit=True)
        if source["type"] != "folder":
            raise AppError("folder_only_delete", 400)
        app.state.store.remove_station(source, station_id)

    @api.post("/sources/{source_id}/refresh")
    async def refresh_source(source_id: str, user: dict = Depends(auth.active_user)):
        source = source_for(source_id, user, edit=True)
        if source["type"] != "playlist" or not source["url"]:
            raise AppError("cannot_refresh", 400)
        await refresh(source)
        return describe(source, user, set())

    @api.delete("/sources/{source_id}", status_code=204)
    async def delete_source(source_id: str, user: dict = Depends(auth.active_user)):
        source_for(source_id, user, edit=True)
        app.state.store.remove(source_id)

    @api.put("/sources/{source_id}/hidden", status_code=204)
    async def hide_source(source_id: str, user: dict = Depends(auth.active_user)):
        source_for(source_id, user)
        app.state.db.set_source_hidden(user["id"], source_id, True)

    @api.delete("/sources/{source_id}/hidden", status_code=204)
    async def show_source(source_id: str, user: dict = Depends(auth.active_user)):
        app.state.db.set_source_hidden(user["id"], source_id, False)

    @api.get("/stations/{station_id}/title")
    async def title(station_id: str, user: dict = Depends(auth.active_user)):
        url = station_for(station_id, user)[0]["url"]
        key = (url, PUBLIC_ONLY.get())
        cached_at, task = app.state.titles.get(key, (0, None))
        if task is None or time.monotonic() - cached_at > 10:  # one upstream request for all listeners
            task = asyncio.create_task(icy.read_title(app.state.http, url, cfg.allow_loopback))
            app.state.titles[key] = (time.monotonic(), task)
        return {"title": await asyncio.shield(task)}

    @api.get("/stations/{station_id}/info")
    async def info(station_id: str, user: dict = Depends(auth.active_user)):
        url = station_for(station_id, user)[0]["url"]
        return await stream_info.read_info(app.state.http, url, cfg.allow_loopback)

    @api.get("/stations/{station_id}/logo")
    async def logo(station_id: str, user: dict = Depends(auth.active_user)):
        url = station_for(station_id, user)[0]["logo"]
        if not url:
            raise AppError("station_not_found", 404)
        cache, key = app.state.logos, (url, PUBLIC_ONLY.get())
        if key not in cache:
            data, content_type = await fetch_bytes(app.state.http, url, cfg.allow_loopback, MAX_LOGO)
            content_type = content_type.split(";")[0].strip().lower()
            if content_type not in LOGO_TYPES:
                raise AppError("not_image", 415)
            if len(cache) >= 200:
                cache.pop(next(iter(cache)))
            cache[key] = (data, content_type)
        data, content_type = cache[key]
        headers = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}
        return Response(data, media_type=content_type, headers=headers)

    @api.get("/stations/{station_id}/stream")
    async def stream(station_id: str, request: Request, user: dict = Depends(auth.active_user)):
        url = station_for(station_id, user)[0]["url"]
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
