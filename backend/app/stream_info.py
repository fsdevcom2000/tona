"""Technical details of a stream, taken from the response headers of the station."""
import asyncio

import httpx

from .net import FetchError, open_url
from .playlist import decode

# field -> response header
HEADERS = {
    "contentType": "content-type", "bitrate": "icy-br", "sampleRate": "icy-sr", "name": "icy-name",
    "genre": "icy-genre", "description": "icy-description", "website": "icy-url", "server": "server",
}


def describe(raw: list[tuple[bytes, bytes]]) -> dict:
    headers = {k.lower(): v for k, v in raw}
    info = {field: decode(headers.get(header.encode(), b"")).strip()[:300] for field, header in HEADERS.items()}
    # Icecast may send "128,128" or put the values into ice-audio-info.
    audio = dict(
        part.split("=", 1) for part in decode(headers.get(b"ice-audio-info", b"")).split(";") if "=" in part
    )
    info["bitrate"] = info["bitrate"].split(",")[0] or audio.get("ice-bitrate", audio.get("bitrate", ""))
    info["sampleRate"] = info["sampleRate"] or audio.get("ice-samplerate", audio.get("samplerate", ""))
    info["channels"] = audio.get("ice-channels", audio.get("channels", ""))
    return info


async def read_info(client: httpx.AsyncClient, url: str, allow_loopback: bool) -> dict:
    try:
        async with asyncio.timeout(8):
            async with open_url(client, url, allow_loopback, {"Icy-MetaData": "1"}) as response:
                return {"available": True, **describe(response.headers.raw)}
    except (FetchError, TimeoutError, ValueError):
        return {"available": False}
