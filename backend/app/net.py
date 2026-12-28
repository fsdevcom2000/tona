"""Outgoing HTTP with basic SSRF protection.

Private networks are allowed on purpose: LAN radio servers are a normal use case.
Loopback, link-local (cloud metadata), multicast and unspecified addresses are not.
"""
import asyncio
import ipaddress
import socket
from contextlib import asynccontextmanager
from urllib.parse import urljoin, urlsplit

import httpx

from .errors import FetchError

USER_AGENT = "Tona/2.0"
MAX_REDIRECTS = 5


async def check_url(url: str, allow_loopback: bool) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("bad_url")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            parts.hostname, parts.port or 80, type=socket.SOCK_STREAM
        )
    except (OSError, ValueError) as exc:
        raise FetchError("host_not_found", host=parts.hostname) from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        forbidden = ip.is_link_local or ip.is_multicast or ip.is_unspecified
        if forbidden or (ip.is_loopback and not allow_loopback):
            raise FetchError("forbidden_address")


@asynccontextmanager
async def open_url(client: httpx.AsyncClient, url: str, allow_loopback: bool, headers: dict | None = None):
    """Streaming GET that validates every redirect hop."""
    response = None
    try:
        for _ in range(MAX_REDIRECTS + 1):
            await check_url(url, allow_loopback)
            request = client.build_request("GET", url, headers=headers)
            response = await client.send(request, stream=True, follow_redirects=False)
            if not response.is_redirect:
                break
            url = urljoin(url, response.headers.get("location", ""))
            await response.aclose()
        else:
            raise FetchError("too_many_redirects")
        if response.status_code >= 400:
            raise FetchError("server_status", status=response.status_code)
        yield response
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise FetchError("fetch_failed") from exc
    finally:
        if response is not None:
            await response.aclose()


async def fetch_bytes(client: httpx.AsyncClient, url: str, allow_loopback: bool, limit: int) -> tuple[bytes, str]:
    try:
        async with asyncio.timeout(15):
            async with open_url(client, url, allow_loopback) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > limit:
                        raise FetchError("too_large")
                return bytes(body), response.headers.get("content-type", "")
    except TimeoutError as exc:
        raise FetchError("timeout") from exc
