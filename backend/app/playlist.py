"""M3U / M3U8 / PLS parsing."""
import re
from urllib.parse import urljoin, urlsplit

ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
MAX_STATIONS = 2000  # per playlist; the store cuts the rest and reports how many


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _split_extinf(line: str) -> tuple[str, str]:
    """Split at the first comma that is not inside a quoted attribute."""
    quoted = False
    for i, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == "," and not quoted:
            return line[:i], line[i + 1:].strip()
    return line, ""


def _station(url: str, name: str = "", logo: str = "", group: str = "") -> dict:
    return {"url": url, "name": name or urlsplit(url).hostname or url, "logo": logo, "group": group}


def _absolute(url: str, base: str) -> str | None:
    full = urljoin(base, url) if base else url
    return full if urlsplit(full).scheme in ("http", "https") else None


def _parse_pls(lines: list[str], base: str) -> list[dict]:
    values = dict(line.split("=", 1) for line in lines if "=" in line)
    values = {k.strip().lower(): v.strip() for k, v in values.items()}
    stations = []
    for key, raw in values.items():
        if key.startswith("file") and (url := _absolute(raw, base)):
            stations.append(_station(url, values.get("title" + key[4:], "")))
    return stations


def parse(text: str, base: str = "") -> list[dict]:
    lines = [line.strip() for line in text.splitlines()]
    if any(line.lower() == "[playlist]" for line in lines):
        return _parse_pls(lines, base)
    # An HLS manifest is a single stream, not a list of stations.
    if any(line.startswith(("#EXT-X-TARGETDURATION", "#EXT-X-STREAM-INF")) for line in lines):
        return [_station(base)] if base else []

    stations: list[dict] = []
    info: dict = {}
    group = ""
    for line in lines:
        if line.startswith("#EXTINF"):
            head, name = _split_extinf(line)
            attrs = {k.lower(): v for k, v in ATTR_RE.findall(head)}
            info = {"name": name, "logo": attrs.get("tvg-logo", ""), "group": attrs.get("group-title", "")}
        elif line.startswith("#EXTGRP:"):
            group = line[8:].strip()
        elif line and not line.startswith(("#", "<")) and " " not in line:
            if url := _absolute(line, base):
                logo = _absolute(info["logo"], base) if info.get("logo") else None
                stations.append(_station(url, info.get("name", ""), logo or "", info.get("group") or group))
            info = {}
    return stations
