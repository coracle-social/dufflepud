from dufflepud import fetch, preview

URL = 'https://example.com/post'


def parse(html):
    return preview._parse(URL, fetch.Response(URL, 200, 'text/html', 'utf-8', html.encode()))


def test_falls_back_past_broken_json_ld():
    for json_ld in ['', '{"@type": "Thing",}', '[1]', '{"@type": ["Article", "NewsArticle"], "name": "LD"}', '{"@type": "Thing", "name": {"x": 1}}']:
        html = f'<title>Title</title><script type="application/ld+json">{json_ld}</script>'

        assert parse(html) == {'title': 'Title', 'description': '', 'image': '', 'url': URL}, json_ld


def test_resolves_images_and_drops_non_web_ones():
    assert parse('<meta property="og:image" content="/i.png">')['image'] == 'https://example.com/i.png'

    for image in ['javascript:alert(1)', 'data:image/png;base64,AAAA', 'file:///etc/passwd', 'http://[abc']:
        assert parse(f'<title>T</title><meta property="og:image" content="{image}">')['image'] == '', image
