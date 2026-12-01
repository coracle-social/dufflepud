import json
from urllib.parse import urlencode, urljoin, urlsplit
from bs4 import BeautifulSoup
from linkpreview import Link, LinkPreview
from dufflepud import fetch

USER_AGENT = 'Mozilla/5.0 (compatible; Dufflepud/1.0; +https://github.com/coracle-social/dufflepud)'

# Some sites only serve OpenGraph tags to crawlers they recognize, so an incomplete page is fetched again as Facebook's.
CRAWLER_USER_AGENT = 'facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)'

# YouTube rate-limits page fetches from servers but answers its oEmbed API.
YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be'}

HTML_TYPES = {'text/html', 'application/xhtml+xml'}


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _make(url, title, description, image):
    if not (_text(title) or _text(image)):
        return None

    return {'title': _text(title), 'description': _text(description), 'image': _text(image), 'url': url}


def _is_ok(response):
    return response is not None and 200 <= response.status < 300


def _is_complete(preview):
    return preview is not None and preview['image'] and preview['description']


def _richness(preview):
    return 0 if preview is None else sum(1 for key in ('title', 'description', 'image') if preview[key])


def _parse(url, response):
    if not _is_ok(response) or response.content_type not in HTML_TYPES:
        return None

    soup = BeautifulSoup(response.body, 'html.parser', from_encoding=response.charset)
    parsed = LinkPreview(Link(response.url), soup=soup)
    image = _text(parsed.image)

    return _make(url, parsed.title, parsed.description, urljoin(response.url, image) if image else '')


async def _load_youtube(url):
    response = await fetch.get(f"https://www.youtube.com/oembed?{urlencode({'url': url, 'format': 'json'})}", USER_AGENT)

    if not _is_ok(response):
        return None

    try:
        oembed = json.loads(response.body)
    except ValueError:
        return None

    return _make(url, oembed.get('title'), '', oembed.get('thumbnail_url'))


async def _load_page(url):
    response = await fetch.get(url, USER_AGENT)

    if _is_ok(response) and response.content_type.startswith('image/'):
        return _make(url, '', '', url)

    preview = _parse(url, response)

    if not _is_complete(preview):
        # max keeps the first of equals, so the honest fetch wins ties.
        preview = max([preview, _parse(url, await fetch.get(url, CRAWLER_USER_AGENT))], key=_richness)

    return preview


async def load(url):
    if urlsplit(url).hostname in YOUTUBE_HOSTS:
        preview = await _load_youtube(url)

        if preview:
            return preview

    return await _load_page(url)
