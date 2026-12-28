"""Current track title from ICY (Shoutcast/Icecast) metadata."""
import asyncio
import re

import httpx

from .net import FetchError, open_url
from .playlist import decode

TITLE_RE = re.compile(rb"StreamTitle='(.*?)';", re.S)


def extract_title(block: bytes) -> str:
    match = TITLE_RE.search(block)
    return decode(match.group(1)).strip() if match else ""


async def read_title(client: httpx.AsyncClient, url: str, allow_loopback: bool) -> str:
    try:
        async with asyncio.timeout(10):
            async with open_url(client, url, allow_loopback, {"Icy-MetaData": "1"}) as response:
                interval = int(response.headers.get("icy-metaint", 0))
                if not 0 < interval <= 1_000_000:
                    return ""
                buffer = bytearray()
                async for chunk in response.aiter_raw():
                    buffer += chunk
                    if len(buffer) > interval:
                        length = buffer[interval] * 16
                        if len(buffer) >= interval + 1 + length:
                            return extract_title(bytes(buffer[interval + 1:interval + 1 + length]))
    except (FetchError, TimeoutError, ValueError):
        pass
    return ""
