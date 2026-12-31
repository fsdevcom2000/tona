"""Server-side recording of streams to Ogg Opus or MP3.

The stream is downloaded here (every address goes through the SSRF check) and piped into
ffmpeg, which is only allowed to read that pipe and never opens network connections itself.
"""
import asyncio
import logging
import shutil
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from .config import Settings
from .db import Database
from .net import PUBLIC_ONLY, FetchError, fetch_bytes, open_url
from .playlist import decode
from .schedule import occurrence

log = logging.getLogger("uvicorn.error")
BITRATES = (32, 64, 96, 128)
# format -> file extension, MIME type, ffmpeg output options
FORMATS = {
    "opus": ("ogg", "audio/ogg", ("-c:a", "libopus", "-f", "ogg")),
    "mp3": ("mp3", "audio/mpeg", ("-c:a", "libmp3lame", "-f", "mp3")),
}
RETRY_SECONDS = 3


def is_hls(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(".m3u8")


def estimate(bitrate: int, seconds: int) -> int:
    return bitrate * 1000 // 8 * seconds


class Recorder:
    def __init__(self, cfg: Settings, db: Database, client: httpx.AsyncClient):
        self.cfg, self.db, self.client = cfg, db, client
        self.folder = cfg.data_dir / "recordings"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.ffmpeg = shutil.which(cfg.ffmpeg)
        self.tasks: dict[int, asyncio.Task] = {}
        self.stops: dict[int, asyncio.Event] = {}
        self.wake = asyncio.Event()
        self.scheduler: asyncio.Task | None = None

    def path(self, row: dict) -> Path:
        return self.folder / f"{row['id']}.{FORMATS[row['format']][0]}"

    def start(self) -> None:
        # Whatever was running when the server went down keeps the part already written.
        for row in self.db.recordings(status="recording"):
            self._finish(row, 0)
        self.scheduler = asyncio.create_task(self._schedule())

    async def close(self) -> None:
        if self.scheduler:
            self.scheduler.cancel()
        for stop in self.stops.values():
            stop.set()
        if self.tasks:
            await asyncio.wait(self.tasks.values(), timeout=10)

    async def stop(self, recording_id: int) -> None:
        if task := self.tasks.get(recording_id):
            self.stops[recording_id].set()
            await asyncio.wait({task}, timeout=20)

    async def remove(self, recording_id: int) -> None:
        await self.stop(recording_id)
        if row := self.db.recording(recording_id):
            self.path(row).unlink(missing_ok=True)
        self.db.delete_recording(recording_id)

    async def _schedule(self) -> None:
        cleaned = 0.0
        while True:
            try:
                self.run_due()
                if time.monotonic() - cleaned > 3600:
                    cleaned = time.monotonic()
                    self.cleanup()
            except Exception:
                log.exception("Recording scheduler failed")
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), 2)
            except TimeoutError:
                pass

    def run_due(self) -> None:
        now = int(time.time())
        for row in self.db.recordings(status="scheduled"):
            if row["id"] in self.tasks or row["start_at"] > now:
                continue
            user = self.db.user(row["user_id"])
            if row["repeat_days"]:
                self._plan_next(row, now)
            if row["start_at"] + row["duration"] <= now:
                self._fail(row["id"], "record_missed")
            elif not user or not user["active"]:
                self._fail(row["id"], "forbidden")
            elif not self.ffmpeg:
                self._fail(row["id"], "record_unavailable")
            elif any(r["user_id"] == row["user_id"] for r in self.db.recordings(status="recording")):
                self._fail(row["id"], "record_overlap")
            elif self._used(row["user_id"]) + estimate(row["bitrate"], row["duration"]) > self.cfg.record_quota_mb * 1_000_000:
                self._fail(row["id"], "record_quota")
            elif len(self.tasks) >= self.cfg.record_max_concurrent:
                self._fail(row["id"], "record_busy")
            else:
                self.db.update_recording(row["id"], status="recording")
                self.stops[row["id"]] = asyncio.Event()
                self.tasks[row["id"]] = asyncio.create_task(self._record(row))

    def _used(self, user_id: int) -> int:
        return sum(row["size"] for row in self.db.recordings(user_id=user_id))

    def _plan_next(self, row: dict, now: int) -> None:
        """The series moves on to a new row; this one stays as a single recording."""
        after = max(row["start_at"] + 60, now - row["duration"] + 1)  # skip what was missed entirely
        start = occurrence(row["repeat_days"], row["repeat_time"], row["timezone"], after)
        self.db.create_recording(
            row["user_id"], row["station_id"], row["station_name"], row["url"], start, row["duration"],
            row["bitrate"], row["repeat_days"], row["repeat_time"], row["timezone"], row["restricted"], row["format"],
        )
        self.db.update_recording(row["id"], repeat_days="")

    def cleanup(self) -> None:
        limit = int(time.time()) - self.cfg.record_keep_days * 86400
        for row in self.db.recordings():
            if row["status"] in ("done", "failed") and row["ended"] < limit:
                self.path(row).unlink(missing_ok=True)
                self.db.delete_recording(row["id"])
        known = {self.path(row).name for row in self.db.recordings()}
        for file in self.folder.iterdir():  # files of deleted users
            if file.name not in known:
                file.unlink(missing_ok=True)

    def _fail(self, recording_id: int, code: str) -> None:
        self.db.update_recording(recording_id, status="failed", error=code, ended=int(time.time()), size=0)

    def _finish(self, row: dict, seconds: int) -> None:
        recording_id, file = row["id"], self.path(row)
        size = file.stat().st_size if file.exists() else 0
        if size < 1000:
            file.unlink(missing_ok=True)
            self._fail(recording_id, "record_no_audio")
        else:
            self.db.update_recording(recording_id, status="done", size=size, length=seconds, ended=int(time.time()))

    async def _record(self, row: dict) -> None:
        recording_id = row["id"]
        PUBLIC_ONLY.set(bool(row["restricted"]))  # this task only
        started = time.monotonic()
        seconds = max(1, row["start_at"] + row["duration"] - int(time.time()))
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                self.ffmpeg, "-hide_banner", "-loglevel", "quiet", "-protocol_whitelist", "pipe,fd",
                "-i", "pipe:0", "-vn", "-ac", "2", "-b:a", f"{row['bitrate']}k", "-t", str(seconds),
                *FORMATS[row["format"]][2], "-y", str(self.path(row)),
                stdin=asyncio.subprocess.PIPE,
            )
            feeder = asyncio.create_task(self._feed(row["url"], process.stdin))
            stopped = asyncio.create_task(self.stops[recording_id].wait())
            exited = asyncio.create_task(process.wait())
            await asyncio.wait({feeder, stopped, exited}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
            for task in (feeder, stopped):
                task.cancel()
            await asyncio.gather(feeder, stopped, return_exceptions=True)
            process.stdin.close()
            try:
                await asyncio.wait_for(asyncio.shield(exited), 15)
            except TimeoutError:
                process.kill()
                await exited
            self._finish(row, int(time.monotonic() - started))
        except Exception:
            log.exception("Recording %s failed", recording_id)
            self._fail(recording_id, "record_failed")
        finally:
            if process and process.returncode is None:
                process.kill()
            self.tasks.pop(recording_id, None)
            self.stops.pop(recording_id, None)

    async def _feed(self, url: str, sink: asyncio.StreamWriter) -> None:
        """Copies the stream into ffmpeg, reconnecting until cancelled."""
        while True:
            try:
                if is_hls(url):
                    await self._feed_hls(url, sink)
                else:
                    async with open_url(self.client, url, self.cfg.allow_loopback) as response:
                        async for chunk in response.aiter_bytes():
                            sink.write(chunk)
                            await sink.drain()
            except (FetchError, httpx.HTTPError) as exc:
                log.warning("Recording stream interrupted: %s", exc)
            except (BrokenPipeError, ConnectionResetError):
                return  # ffmpeg is gone
            await asyncio.sleep(RETRY_SECONDS)

    async def _text(self, url: str) -> list[str]:
        data, _ = await fetch_bytes(self.client, url, self.cfg.allow_loopback, 1_000_000)
        return [line.strip() for line in decode(data).splitlines() if line.strip()]

    async def _feed_hls(self, url: str, sink: asyncio.StreamWriter) -> None:
        lines = await self._text(url)
        if any(line.startswith("#EXT-X-STREAM-INF") for line in lines):  # master playlist
            url = urljoin(url, next((line for line in lines if not line.startswith("#")), ""))
            lines = await self._text(url)
        seen: list[str] = []
        first = True
        while True:
            if any(line.startswith("#EXT-X-KEY") and "METHOD=NONE" not in line for line in lines):
                raise FetchError("fetch_failed")  # encrypted streams are not supported
            segments = [urljoin(url, line) for line in lines if not line.startswith("#")]
            if first:
                for line in lines:  # fMP4 streams need their header once
                    if line.startswith("#EXT-X-MAP") and 'URI="' in line:
                        segments.insert(0, urljoin(url, line.split('URI="')[1].split('"')[0]))
                first = False
            for segment in segments:
                if segment in seen:
                    continue
                data, _ = await fetch_bytes(self.client, segment, self.cfg.allow_loopback, 20_000_000)
                sink.write(data)
                await sink.drain()
                seen = [*seen[-200:], segment]
            if "#EXT-X-ENDLIST" in lines:
                return
            await asyncio.sleep(2)
            lines = await self._text(url)
