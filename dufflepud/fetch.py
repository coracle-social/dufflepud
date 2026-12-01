import asyncio, ipaddress, re, socket
from collections.abc import Callable
from dataclasses import dataclass
import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from yarl import URL

# Fetches URLs that clients hand us, so it only ever connects to addresses its caller allows.

MAX_BYTES = 1024 * 1024
MAX_REDIRECTS = 5
REDIRECT_STATUSES = {301, 302, 303, 307, 308}

# IPv4-mapped, NAT64 and IPv4-compatible addresses carry an IPv4 address in their last 32 bits, which decides where they lead.
IPV4_CARRYING_NETWORKS = [ipaddress.ip_network(network) for network in ('::ffff:0:0/96', '64:ff9b::/96', '::/96')]

# Resolvers read a host whose last label is a number as an IPv4 address, e.g. 127.1, 2130706433 or 0x7f.1.
NUMERIC_LABEL = re.compile(r'[0-9]+|0x[0-9a-f]*', re.IGNORECASE)


@dataclass(frozen=True)
class Fetcher:
    user_agent: str
    # Media types to ask for; a response of any other type comes back without its body.
    accept: frozenset[str]
    is_allowed_address: Callable[[str], bool]


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    content_type: str
    charset: str | None
    body: bytes


def is_public(address):
    ip = ipaddress.ip_address(address.split('%')[0])

    if any(ip in network for network in IPV4_CARRYING_NETWORKS):
        ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)

    return ip.is_global and not ip.is_multicast


class GuardedResolver(AbstractResolver):
    # aiohttp connects to exactly what this returns, so a hostname can't pass the check and then connect somewhere else.

    def __init__(self, is_allowed_address):
        self._resolver = ThreadedResolver()
        self._is_allowed_address = is_allowed_address

    async def resolve(self, host, port=0, family=socket.AF_INET):
        resolved = await self._resolver.resolve(host, port, family)
        addresses = [address for address in resolved if self._is_allowed_address(address['host'])]

        if not addresses:
            raise OSError(f"{host} has no allowed address")

        return addresses

    async def close(self):
        await self._resolver.close()


def _is_allowed_url(url, is_allowed_address):
    if url.scheme not in ('http', 'https') or not url.host:
        return False

    try:
        ipaddress.ip_address(url.host)
    except ValueError:
        # aiohttp hands hosts like 127.1 to the OS resolver as names, which reads them as addresses, so refuse anything shaped like one.
        return ':' not in url.host and not NUMERIC_LABEL.fullmatch(url.host.rstrip('.').rsplit('.', 1)[-1])

    # aiohttp skips the resolver for IP literals, so check those here.
    return is_allowed_address(url.host)


async def _read(response):
    body = bytearray()

    async for chunk in response.content.iter_chunked(64 * 1024):
        body += chunk

        if len(body) >= MAX_BYTES:
            break

    return bytes(body[:MAX_BYTES])


# Follows redirects itself so every hop is checked, and gives up at deadline (an event loop time) however many hops there are.
async def get(fetcher, url, deadline):
    headers = {'User-Agent': fetcher.user_agent, 'Accept': ', '.join([*sorted(fetcher.accept), '*/*;q=0.8'])}

    try:
        async with asyncio.timeout_at(deadline):
            connector = aiohttp.TCPConnector(resolver=GuardedResolver(fetcher.is_allowed_address))

            # aiohttp's default 8190-byte limit on a header line refuses YouTube's pages, among others.
            async with aiohttp.ClientSession(connector=connector, headers=headers, max_field_size=64 * 1024) as session:
                target = URL(url)

                for _ in range(MAX_REDIRECTS + 1):
                    if not _is_allowed_url(target, fetcher.is_allowed_address):
                        return None

                    async with session.get(target, allow_redirects=False) as response:
                        location = response.headers.get('Location')

                        if response.status in REDIRECT_STATUSES and location:
                            target = target.join(URL(location))
                            continue

                        return Response(
                            url=str(response.url),
                            status=response.status,
                            content_type=response.content_type,
                            charset=response.charset,
                            body=await _read(response) if response.content_type in fetcher.accept else b'',
                        )
    except (aiohttp.ClientError, OSError, TimeoutError, ValueError):
        return None

    return None
