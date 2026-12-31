"""Login, session cookie, roles and user management."""
import asyncio
import logging
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from .config import Settings
from .db import SESSION_TTL, Database, hash_password, verify_password
from .errors import AppError

log = logging.getLogger("uvicorn.error")
COOKIE = "tona_session"
USERNAME = r"^[A-Za-z0-9_.-]{3,32}$"
WINDOW = 15 * 60
Role = Literal["admin", "editor", "listener"]
_DUMMY_HASH = hash_password(secrets.token_hex(16))  # equal timing for unknown users


class Login(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=128)


class PasswordChange(BaseModel):
    current: str = Field(max_length=128)
    new: str = Field(min_length=8, max_length=128)


class Language(BaseModel):
    language: str = Field(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")


class RecordingSettings(BaseModel):
    bitrate: Literal[32, 64, 96, 128] | None = None
    format: Literal["opus", "mp3"] | None = None


class NewUser(BaseModel):
    username: str = Field(pattern=USERNAME)
    password: str = Field(min_length=8, max_length=128)
    role: Role = "listener"


class UserPatch(BaseModel):
    password: str | None = Field(None, min_length=8, max_length=128)
    role: Role | None = None
    active: bool | None = None


class Limiter:
    """In-memory sliding window of login attempts."""

    def __init__(self):
        self.hits: dict[str, list[float]] = {}

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        if len(self.hits) > 10_000:
            self.hits = {k: v for k, v in self.hits.items() if now - v[-1] < WINDOW}
        recent = [t for t in self.hits.get(key, []) if now - t < WINDOW]
        if len(recent) >= limit:
            self.hits[key] = recent
            raise AppError("too_many_attempts", 429)
        self.hits[key] = [*recent, now]


def bootstrap(db: Database, cfg: Settings) -> None:
    """Creates the first administrator in an empty database."""
    if db.has_users():
        return
    password = cfg.admin_password
    if password and len(password) < 8:
        raise RuntimeError("ADMIN_PASSWORD must be at least 8 characters")
    generated = not password
    password = password or secrets.token_urlsafe(12)
    db.create_user(cfg.admin_username, hash_password(password), "admin")
    shown = password if generated else "(from ADMIN_PASSWORD)"
    log.warning("Created administrator: login=%s password=%s", cfg.admin_username, shown)


def current_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE)
    user = request.app.state.db.session_user(token) if token else None
    if not user:
        raise AppError("auth_required", 401)
    return user


def csrf(request: Request) -> None:
    # A custom header forces a CORS preflight; together with SameSite=Strict this blocks CSRF.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-tona") != "1":
        raise AppError("csrf", 403)


def active_user(user: dict = Depends(current_user)) -> dict:
    if user["must_change"]:
        raise AppError("must_change", 403)
    return user


def editor(user: dict = Depends(active_user)) -> dict:
    if user["role"] not in ("admin", "editor"):
        raise AppError("forbidden", 403)
    return user


def admin(user: dict = Depends(active_user)) -> dict:
    if user["role"] != "admin":
        raise AppError("forbidden", 403)
    return user


def profile(user: dict) -> dict:
    return {
        "id": user["id"], "username": user["username"], "role": user["role"],
        "active": bool(user["active"]), "mustChange": bool(user["must_change"]), "lastLogin": user["last_login"], "language": user["language"], "recordBitrate": user["record_bitrate"], "recordFormat": user["record_format"],
    }


def build_router(cfg: Settings) -> APIRouter:
    router = APIRouter(prefix="/api", dependencies=[Depends(csrf)])
    limiter = Limiter()

    def set_session_cookie(request: Request, response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE, token, max_age=SESSION_TTL, path="/",
            httponly=True, samesite="strict", secure=cfg.cookie_secure or request.url.scheme == "https",
        )

    def start_session(request: Request, response: Response, user_id: int) -> None:
        set_session_cookie(request, response, request.app.state.db.create_session(user_id))

    @router.post("/auth/login")
    async def login(body: Login, request: Request, response: Response):
        db: Database = request.app.state.db
        ip = request.client.host if request.client else ""
        key = f"{ip}|{body.username.lower()}"
        limiter.check(ip, 30)
        limiter.check(key, 5)
        user = db.user_by_name(body.username)
        valid = await asyncio.to_thread(verify_password, body.password, user["password"] if user else _DUMMY_HASH)
        user = db.user(user["id"]) if user else None  # may have changed while hashing
        if not (valid and user and user["active"]):
            log.warning("Failed login for %r from %s", body.username, ip)
            raise AppError("bad_credentials", 401)
        limiter.hits.pop(key, None)
        db.update_user(user["id"], last_login=int(time.time()))
        start_session(request, response, user["id"])
        return profile(db.user(user["id"]))

    @router.post("/auth/logout", status_code=204)
    async def logout(request: Request, response: Response):
        if token := request.cookies.get(COOKIE):
            request.app.state.db.delete_session(token)
        response.delete_cookie(COOKIE, path="/")

    @router.get("/auth/me")
    async def me(request: Request, response: Response, user: dict = Depends(current_user)):
        # Every opening of the app renews the session: it ends after 30 days without use.
        token = request.cookies[COOKIE]
        request.app.state.db.extend_session(token)
        set_session_cookie(request, response, token)
        return profile(user)

    @router.post("/auth/password")
    async def change_password(
        body: PasswordChange, request: Request, response: Response, user: dict = Depends(current_user)
    ):
        db: Database = request.app.state.db
        limiter.check(f"password|{user['id']}", 10)
        if not await asyncio.to_thread(verify_password, body.current, user["password"]):
            raise AppError("wrong_password", 400)
        if body.new == body.current:
            raise AppError("same_password", 400)
        hashed = await asyncio.to_thread(hash_password, body.new)
        db.update_user(user["id"], password=hashed, must_change=0)
        db.delete_user_sessions(user["id"])  # sign out every other device
        start_session(request, response, user["id"])
        return profile(db.user(user["id"]))

    @router.put("/auth/language", status_code=204)
    async def set_language(body: Language, request: Request, user: dict = Depends(current_user)):
        request.app.state.db.update_user(user["id"], language=body.language)

    @router.put("/auth/recording", status_code=204)
    async def set_recording(body: RecordingSettings, request: Request, user: dict = Depends(active_user)):
        if body.bitrate:
            request.app.state.db.update_user(user["id"], record_bitrate=body.bitrate)
        if body.format:
            request.app.state.db.update_user(user["id"], record_format=body.format)

    @router.get("/users", dependencies=[Depends(admin)])
    async def users(request: Request):
        return [profile(u) for u in request.app.state.db.users()]

    @router.post("/users", status_code=201, dependencies=[Depends(admin)])
    async def create_user(body: NewUser, request: Request):
        db: Database = request.app.state.db
        hashed = await asyncio.to_thread(hash_password, body.password)
        if db.user_by_name(body.username):
            raise AppError("user_exists", 409)
        return profile(db.create_user(body.username, hashed, body.role))

    def other_user(request: Request, user_id: int, me: dict) -> dict:
        # Admins cannot edit themselves here, so at least one active admin always remains.
        if user_id == me["id"]:
            raise AppError("self_change", 400)
        user = request.app.state.db.user(user_id)
        if not user:
            raise AppError("user_not_found", 404)
        return user

    @router.patch("/users/{user_id}")
    async def update_user(user_id: int, body: UserPatch, request: Request, me: dict = Depends(admin)):
        db: Database = request.app.state.db
        hashed = await asyncio.to_thread(hash_password, body.password) if body.password else None
        me = admin(active_user(current_user(request)))  # rights may have changed while hashing
        other_user(request, user_id, me)
        if hashed:
            db.update_user(user_id, password=hashed, must_change=1)
        if body.role:
            db.update_user(user_id, role=body.role)
        if body.active is not None:
            db.update_user(user_id, active=int(body.active))
        if hashed or body.active is False:
            db.delete_user_sessions(user_id)
        return profile(db.user(user_id))

    @router.delete("/users/{user_id}", status_code=204)
    async def delete_user(user_id: int, request: Request, me: dict = Depends(admin)):
        other_user(request, user_id, me)
        request.app.state.db.delete_user(user_id)
        store = request.app.state.store
        for source in [s for s in store.sources if s.get("owner") == user_id]:
            store.remove(source["id"])

    return router
