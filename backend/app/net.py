"""Outgoing HTTP with SSRF protection.

Private networks are allowed on purpose: LAN radio servers are a normal use case.
Loopback, link-local (cloud metadata), multicast and unspecified addresses are not.

The addresses are checked at the moment of connecting, and the connection goes to exactly
the checked address, so a second DNS answer cannot swap it. The URL keeps the host name,
which means TLS verifies the certificate against that name as usual.
"""
import asyncio
import ipaddress
import socket
from contextlib import asynccontextmanager
from contextvars import ContextVar
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from .errors import FetchError

USER_AGENT = "Tona/2.0"
MAX_REDIRECTS = 5
CONNECT_ATTEMPTS = 4  # addresses of one name that are tried

# Set for addresses that came from an untrusted user. Tasks inherit the value they were created in.
PUBLIC_ONLY: ContextVar[bool] = ContextVar("public_only", default=False)


async def resolve(host: str, port: int, allow_loopback: bool) -> list[str]:
    """All addresses of the host; raises if any of them is forbidden."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as exc:
        raise FetchError("host_not_found", host=host) from exc
    addresses = []
    for info in infos:
        address = info[4][0]
        ip = ipaddress.ip_address(address.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        forbidden = ip.is_link_local or ip.is_multicast or ip.is_unspecified
        forbidden = forbidden or (PUBLIC_ONLY.get() and not ip.is_global)
        if forbidden or (ip.is_loopback and not allow_loopback):
            raise FetchError("forbidden_address")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise FetchError("host_not_found", host=host)
    return addresses


async def check_url(url: str, allow_loopback: bool) -> None:
    """Early check with a readable error; the binding one happens when connecting."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError as exc:
        raise FetchError("bad_url") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("bad_url")
    await resolve(parts.hostname, port or 80, allow_loopback)


class GuardedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, allow_loopback: bool):
        self.allow_loopback = allow_loopback
        self.inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        addresses = await resolve(host, port, self.allow_loopback)
        failure: Exception | None = None
        for address in addresses[:CONNECT_ATTEMPTS]:
            try:
                return await self.inner.connect_tcp(address, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                failure = exc
        raise failure

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise FetchError("forbidden_address")

    async def sleep(self, seconds):
        await self.inner.sleep(seconds)


def make_client(allow_loopback: bool, verify=True, **options) -> httpx.AsyncClient:
    # No connections are kept for reuse: one opened for an editor's address must never serve
    # a listener's request. HTTP proxies from the environment are not used for the same reason.
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=0)
    transport = httpx.AsyncHTTPTransport(verify=verify, limits=limits)
    # httpx has no public option for the network backend; the version is pinned and tested.
    transport._pool._network_backend = GuardedBackend(allow_loopback)
    return httpx.AsyncClient(transport=transport, headers={"User-Agent": USER_AGENT}, **options)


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
