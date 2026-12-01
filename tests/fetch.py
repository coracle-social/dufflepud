import asyncio, contextlib
import pytest
from aiohttp import web
from dufflepud import fetch


async def page(request):
    return web.Response(text='<title>ok</title>', content_type='text/html')


async def redirect(request):
    raise web.HTTPFound(request.query['to'])


@contextlib.asynccontextmanager
async def serve(host):
    app = web.Application()
    app.router.add_get('/page', page)
    app.router.add_get('/redirect', redirect)
    runner = web.AppRunner(app)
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


def get(url):
    return asyncio.run(fetch.get(url, 'test'))


def test_is_public():
    assert fetch.is_public('93.184.216.34')
    assert fetch.is_public('2606:4700::1111')

    for address in ['127.0.0.1', '10.0.0.1', '100.64.0.1', '169.254.169.254', '224.0.0.1', '::1', '::ffff:127.0.0.1', 'fe80::1%eth0']:
        assert not fetch.is_public(address), address


def test_fetches_allowed_addresses(monkeypatch):
    monkeypatch.setattr(fetch, 'is_public', lambda address: True)

    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(f'http://localhost:{port}/page', 'test')

    response = asyncio.run(run())

    assert response.status == 200
    assert response.content_type == 'text/html'
    assert response.body == b'<title>ok</title>'


def test_refuses_private_ip_literals():
    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(f'http://127.0.0.1:{port}/page', 'test')

    assert asyncio.run(run()) is None


def test_refuses_hostnames_that_resolve_to_private_addresses():
    async def run():
        async with serve('127.0.0.1') as port:
            return await fetch.get(f'http://localhost:{port}/page', 'test')

    assert asyncio.run(run()) is None


def test_refuses_redirects_to_private_addresses(monkeypatch):
    async def run():
        async with serve('127.0.0.1') as entry, serve('::1') as target:
            url = f'http://127.0.0.1:{entry}/redirect?to=http://[::1]:{target}/page'

            monkeypatch.setattr(fetch, 'is_public', lambda address: True)
            followed = await fetch.get(url, 'test')

            monkeypatch.setattr(fetch, 'is_public', lambda address: address == '127.0.0.1')
            refused = await fetch.get(url, 'test')

            return followed, refused

    followed, refused = asyncio.run(run())

    assert followed.status == 200
    assert refused is None
