"""Sources (playlists and single streams) persisted in one JSON file."""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .errors import AppError
from .playlist import MAX_STATIONS


def station_id(source_id: str, url: str) -> str:
    return hashlib.sha1(f"{source_id}\n{url}".encode()).hexdigest()[:16]


def url_key(url: str) -> str:
    """The same stream written differently (host case, default port, #fragment) gets one key."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    user, at, host = parts.netloc.rpartition("@")
    host = host.lower().removesuffix(":443" if scheme == "https" else ":80").removesuffix(":")
    return urlunsplit((scheme, user + at + host, parts.path or "/", parts.query, ""))


def dedupe(stations: list[dict]) -> list[dict]:
    """Drops repeated stream URLs, keeping the first entry."""
    unique: dict[str, dict] = {}
    for station in stations:
        unique.setdefault(url_key(station["url"]), station)
    return list(unique.values())


class Store:
    def __init__(self, data_dir: Path):
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "library.json"
        self.sources: list[dict] = []
        self.index: dict[str, dict] = {}
        self.is_new = not self.path.exists()
        if not self.is_new:
            try:
                self.sources = json.loads(self.path.read_text("utf-8"))["sources"]
            except (ValueError, KeyError, TypeError):
                # Keep the damaged file for manual recovery instead of overwriting it.
                os.replace(self.path, self.path.with_suffix(f".broken-{int(time.time())}"))
        # Libraries saved by earlier versions may still contain duplicates.
        for source in self.sources:
            source["stations"] = dedupe(source["stations"])
        self._reindex()

    def _reindex(self) -> None:
        self.index = {s["id"]: s for source in self.sources for s in source["stations"]}
        self.owner = {s["id"]: source for source in self.sources for s in source["stations"]}

    def save(self) -> None:
        self._reindex()
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps({"sources": self.sources}, ensure_ascii=False, indent=1), "utf-8")
        os.replace(temp, self.path)

    def get(self, source_id: str) -> dict | None:
        return next((s for s in self.sources if s["id"] == source_id), None)

    def add(self, kind: str, name: str, url: str, stations: list[dict], owner: int | None = None) -> dict:
        source = {"id": uuid.uuid4().hex[:12], "type": kind, "name": name, "url": url, "error": "", "stations": [],
                  "owner": owner}
        self.set_stations(source, stations)
        self.sources.append(source)
        self.save()
        return source

    def set_stations(self, source: dict, stations: list[dict]) -> None:
        unique = dedupe(stations)
        source["duplicates"] = len(stations) - len(unique)
        source["truncated"] = max(0, len(unique) - MAX_STATIONS)
        unique = unique[:MAX_STATIONS]
        source["stations"] = [{**s, "id": station_id(source["id"], s["url"])} for s in unique]
        source["updated"] = int(time.time())
        source["error"] = ""

    def add_station(self, folder: dict, station: dict) -> None:
        key = url_key(station["url"])
        for existing in folder["stations"]:
            if url_key(existing["url"]) == key:
                raise AppError("duplicate_stream", 409, name=existing["name"])
        folder["stations"].append({**station, "id": station_id(folder["id"], station["url"])})
        self.save()

    def remove_station(self, folder: dict, station: str) -> None:
        folder["stations"] = [s for s in folder["stations"] if s["id"] != station]
        self.save()

    def remove(self, source_id: str) -> None:
        self.sources = [s for s in self.sources if s["id"] != source_id]
        self.save()
