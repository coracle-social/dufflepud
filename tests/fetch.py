import asyncio, contextlib
import pytest
from aiohttp import web
from dufflepud import fetch

HTML = frozenset({'text/html'})
ANYWHERE = fetch.Fetcher('test', HTML, lambda address: True)
PUBLIC = fetch.Fetcher('test', HTML, fetch.is_public)


async def page(request):
    return web.Response(text='<title>ok</title>', content_type='text/html')


async def redirect(request):
    raise web.HTTPFound(request.query['to'])


async def stall(request):
    await asyncio.sleep(5)

    return web.Response(text='late')


@contextlib.asynccontextmanager
async def serve(host):
    app = web.Application()
    app.router.add_get('/page', page)
    app.router.add_get('/redirect', redirect)
    app.router.add_get('/stall', stall)
    runner = web.AppRunner(app, handler_cancellation=True)
    await runner.setup()

    try:
        site = web.TCPSite(runner, host, 0)
        await site.start()
    except OSError:
        await runner.cleanup()
        pytest.skip(f"can't listen on {host}")

    try:
        yield site._server.sockets[0].getsockname()[1]
    finally:
        await runner.cleanup()


def deadline(seconds=10):
    return asyncio.get_running_loop().time() + seconds


def test_is_public():
    for address in ['93.184.216.34', '2606:4700::1111', '64:ff9b::808:808']:
        assert fetch.is_public(address), address

    for address in ['127.0.0.1', '10.0.0.1', '100.64.0.1', '169.254.169.254', '224.0.0.1', '::1', '::ffff:127.0.0.1', 'fe80::1%eth0', '64:ff9b::a9fe:a9fe', '::7f00:1']:
        assert not fetch.is_public(address), address


def test_fetches_allowed_addresses():
    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(ANYWHERE, f'http://localhost:{port}/page', deadline())

    response = asyncio.run(run())

    assert response.status == 200
    assert response.content_type == 'text/html'
    assert response.body == b'<title>ok</title>'


def test_refuses_private_ip_literals():
    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(PUBLIC, f'http://127.0.0.1:{port}/page', deadline())

    assert asyncio.run(run()) is None


def test_refuses_hostnames_that_resolve_to_private_addresses():
    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(PUBLIC, f'http://localhost:{port}/page', deadline())

    assert asyncio.run(run()) is None


def test_refuses_non_canonical_ip_literals():
    async def run():
        async with serve('127.0.0.1') as port:
            return [await fetch.get(ANYWHERE, f'http://{host}:{port}/page', deadline()) for host in ['127.1', '2130706433', '0x7f.1', '127.0.0.1.']]

    assert asyncio.run(run()) == [None] * 4


def test_refuses_redirects_to_private_addresses():
    async def run():
        async with serve('127.0.0.1') as entry, serve('::1') as target:
            url = f'http://127.0.0.1:{entry}/redirect?to=http://[::1]:{target}/page'
            only_entry = fetch.Fetcher('test', HTML, lambda address: address == '127.0.0.1')

            return await fetch.get(ANYWHERE, url, deadline()), await fetch.get(only_entry, url, deadline())

    followed, refused = asyncio.run(run())

    assert followed.status == 200
    assert refused is None


def test_gives_up_at_the_deadline_across_redirects():
    async def run():
        async with serve('127.0.0.1') as port:
            url = f'http://127.0.0.1:{port}/redirect?to=/stall'
            started = asyncio.get_running_loop().time()
            response = await fetch.get(ANYWHERE, url, deadline(0.5))

            return response, asyncio.get_running_loop().time() - started

    response, elapsed = asyncio.run(run())

    assert response is None
    assert elapsed < 2
