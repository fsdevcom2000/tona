"""API of the recordings."""
import re
import time
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import access, auth
from .errors import AppError
from .recorder import FORMATS, estimate
from .schedule import intervals, occurrence, zone

MAX_PLANNED = 20
MAX_AHEAD = 30 * 86400


class NewRecording(BaseModel):
    stationId: str = Field(max_length=32)
    minutes: int = Field(ge=1, le=120)
    startAt: int | None = None  # unix time; empty means now
    days: list[int] = Field(default_factory=list, max_length=7)  # repeat on weekdays, Monday is 0
    timezone: str = Field("", max_length=64)


def public(row: dict) -> dict:
    return {
        "id": row["id"], "stationId": row["station_id"], "station": row["station_name"], "startAt": row["start_at"],
        "duration": row["duration"], "length": row["length"], "bitrate": row["bitrate"], "status": row["status"],
        "format": row["format"],
        "size": row["size"], "error": row["error"], "days": [int(d) for d in row["repeat_days"]],
        "time": row["repeat_time"],
    }


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/recordings", dependencies=[Depends(auth.csrf)])

    def own(request: Request, recording_id: int, user: dict) -> dict:
        row = request.app.state.db.recording(recording_id)
        if not row or row["user_id"] != user["id"]:
            raise AppError("recording_not_found", 404)
        return row

    def used_bytes(rows: list[dict]) -> int:
        """Finished files plus the expected size of what is still to come."""
        return sum(
            row["size"] if row["status"] in ("done", "failed") else estimate(row["bitrate"], row["duration"])
            for row in rows
        )

    @router.get("")
    async def listing(request: Request, user: dict = Depends(auth.active_user)):
        state, cfg = request.app.state, request.app.state.cfg
        rows = state.db.recordings(user_id=user["id"])
        for row in rows:
            if row["status"] == "recording" and state.recorder.path(row).exists():
                row["size"] = state.recorder.path(row).stat().st_size
        return {
            "available": bool(state.recorder.ffmpeg),
            "items": [public(row) for row in rows],
            "used": sum(row["size"] for row in rows),
            "quota": cfg.record_quota_mb * 1_000_000,
            "keepDays": cfg.record_keep_days,
            "maxMinutes": cfg.record_max_minutes,
        }

    @router.post("", status_code=201)
    async def create(body: NewRecording, request: Request, user: dict = Depends(auth.active_user)):
        state, cfg = request.app.state, request.app.state.cfg
        recorder = state.recorder
        if not recorder.ffmpeg:
            raise AppError("record_unavailable", 503)
        station, source = access.station_for(state.store, state.db, body.stationId, user)
        now = int(time.time())
        start = body.startAt or now
        if start < now - 120 or start > now + MAX_AHEAD:
            raise AppError("record_past")
        start = max(start, now)
        duration = min(body.minutes, cfg.record_max_minutes) * 60
        days, at = "", ""
        if body.days:
            tz = zone(body.timezone)
            if not body.startAt or not tz or not all(0 <= d <= 6 for d in body.days):
                raise AppError("invalid_request", 422)
            days = "".join(str(d) for d in sorted(set(body.days)))
            at = datetime.fromtimestamp(body.startAt, tz).strftime("%H:%M")
            start = occurrence(days, at, body.timezone, start // 60 * 60)
        rows = state.db.recordings(user_id=user["id"])
        planned = [r for r in rows if r["status"] in ("scheduled", "recording")]
        if len(planned) >= MAX_PLANNED:
            raise AppError("record_too_many", 409)
        new = {"start_at": start, "duration": duration, "repeat_days": days, "repeat_time": at, "timezone": body.timezone}
        horizon = start + MAX_AHEAD  # far enough to meet every weekday of another series
        wanted = intervals(new, horizon)
        if any(s < end and begin < e for r in planned for begin, end in intervals(r, horizon) for s, e in wanted):
            raise AppError("record_overlap", 409)
        if used_bytes(rows) + estimate(user["record_bitrate"], duration) > cfg.record_quota_mb * 1_000_000:
            raise AppError("record_quota", 409)
        if start <= now and len(recorder.tasks) >= cfg.record_max_concurrent:
            raise AppError("record_busy", 409)
        row = state.db.create_recording(
            user["id"], body.stationId, station["name"], station["url"], start, duration, user["record_bitrate"],
            days, at, body.timezone if days else "", access.restricted(source, state.db), user["record_format"],
        )
        recorder.run_due()
        return public(state.db.recording(row))

    @router.post("/{recording_id}/stop", status_code=204)
    async def stop(recording_id: int, request: Request, user: dict = Depends(auth.active_user)):
        own(request, recording_id, user)
        await request.app.state.recorder.stop(recording_id)

    @router.delete("/{recording_id}", status_code=204)
    async def delete(recording_id: int, request: Request, user: dict = Depends(auth.active_user)):
        own(request, recording_id, user)
        await request.app.state.recorder.remove(recording_id)

    @router.get("/{recording_id}/file")
    async def file(recording_id: int, request: Request, download: bool = False,
                   user: dict = Depends(auth.active_user)):
        row = own(request, recording_id, user)
        path = request.app.state.recorder.path(row)
        extension, media_type, _ = FORMATS[row["format"]]
        if row["status"] != "done" or not path.exists():
            raise AppError("recording_not_found", 404)
        name = re.sub(r"[^\w .-]+", "_", row["station_name"]).strip(" ._")[:80] or "radio"
        name = f"{name} {time.strftime('%Y-%m-%d %H-%M', time.gmtime(row['start_at']))} UTC.{extension}"
        return FileResponse(
            path, media_type=media_type, filename=name,
            content_disposition_type="attachment" if download else "inline",
        )

    return router
