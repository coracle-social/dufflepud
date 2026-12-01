import ipaddress, socket
from dataclasses import dataclass
import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from yarl import URL

# Fetches URLs that clients hand us, so it only ever connects to public addresses.

MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = aiohttp.ClientTimeout(total=10)
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    content_type: str
    charset: str | None
    body: bytes


def is_public(address):
    ip = ipaddress.ip_address(address.split('%')[0])

    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped

    return ip.is_global and not ip.is_multicast


class PublicResolver(AbstractResolver):
    # aiohttp connects to exactly what this returns, so a hostname can't pass the check and then connect somewhere private.

    def __init__(self):
        self._resolver = ThreadedResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        addresses = [a for a in await self._resolver.resolve(host, port, family) if is_public(a['host'])]

        if not addresses:
            raise OSError(f"{host} has no public address")

        return addresses

    async def close(self):
        await self._resolver.close()


def _is_allowed(url):
    if url.scheme not in ('http', 'https') or not url.host:
        return False

    # aiohttp skips the resolver for IP literals, so check those here.
    try:
        return is_public(url.host)
    except ValueError:
        return True


async def _read(res):
    body = bytearray()

    async for chunk in res.content.iter_chunked(64 * 1024):
        body += chunk

        if len(body) >= MAX_BYTES:
            break

    return bytes(body[:MAX_BYTES])


async def get(url, user_agent):
    headers = {'User-Agent': user_agent, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8'}
    connector = aiohttp.TCPConnector(resolver=PublicResolver())

    try:
        async with aiohttp.ClientSession(connector=connector, timeout=TIMEOUT, headers=headers) as session:
            target = URL(url)

            for _ in range(MAX_REDIRECTS + 1):
                if not _is_allowed(target):
                    return None

                async with session.get(target, allow_redirects=False) as res:
                    location = res.headers.get('Location')

                    if res.status in REDIRECT_STATUSES and location:
                        target = target.join(URL(location))
                        continue

                    return Response(
                        url=str(res.url),
                        status=res.status,
                        content_type=res.content_type,
                        charset=res.charset,
                        body=await _read(res),
                    )
    except (aiohttp.ClientError, OSError, ValueError):
        return None

    return None
