import asyncio, json
from urllib.parse import urlencode, urljoin, urlsplit
from bs4 import BeautifulSoup
from linkpreview import Link, LinkPreview
from dufflepud import fetch

# Seconds a preview may take, shared by every fetch it makes, so a slow site can't hold a worker thread for long.
TIMEOUT = 10

USER_AGENT = 'Mozilla/5.0 (compatible; Dufflepud/1.0; +https://github.com/coracle-social/dufflepud)'

# Some sites only serve OpenGraph tags to crawlers they recognize, so an incomplete page is fetched again as Facebook's.
CRAWLER_USER_AGENT = 'facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)'

# YouTube rate-limits page fetches from servers but answers its oEmbed API.
YOUTUBE_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be'}

HTML_TYPES = frozenset({'text/html', 'application/xhtml+xml'})

PAGE = fetch.Fetcher(USER_AGENT, HTML_TYPES, fetch.is_public)
CRAWLER = fetch.Fetcher(CRAWLER_USER_AGENT, HTML_TYPES, fetch.is_public)
OEMBED = fetch.Fetcher(USER_AGENT, frozenset({'application/json'}), fetch.is_public)


def _clean(value):
    return value.strip() if isinstance(value, str) else ''


def _find(sources, name):
    for source in sources:
        # linkpreview's JSON-LD and microdata readers raise on malformed markup.
        try:
            value = _clean(getattr(source, name))
        except Exception:
            continue

        if value:
            return value

    return ''


def _absolutize(base, image):
    if not image:
        return ''

    try:
        url = urljoin(base, image)
        scheme = urlsplit(url).scheme
    except ValueError:
        return ''

    # Clients render the image, so only a web URL may come back.
    return url if scheme in ('http', 'https') else ''


def _make(url, title, description, image):
    if not (title or image):
        return None

    return {'title': title, 'description': description, 'image': image, 'url': url}


def _is_ok(response):
    return response is not None and 200 <= response.status < 300


def _is_complete(preview):
    return preview is not None and preview['image'] and preview['description']


def _score(preview):
    return 0 if preview is None else sum(1 for key in ('title', 'description', 'image') if preview[key])


def _parse(url, response):
    if not _is_ok(response):
        return None

    if response.content_type.startswith('image/'):
        return _make(url, '', '', url)

    if response.content_type not in HTML_TYPES:
        return None

    soup = BeautifulSoup(response.body, 'html.parser', from_encoding=response.charset)
    sources = LinkPreview(Link(response.url), soup=soup).sources
    image = _absolutize(response.url, _find(sources, 'image'))

    return _make(url, _find(sources, 'title'), _find(sources, 'description'), image)


def _is_youtube(url):
    try:
        return urlsplit(url).hostname in YOUTUBE_HOSTS
    except ValueError:
        return False


async def _load_youtube(url, deadline):
    response = await fetch.get(OEMBED, f"https://www.youtube.com/oembed?{urlencode({'url': url, 'format': 'json'})}", deadline)

    if not _is_ok(response):
        return None

    try:
        oembed = json.loads(response.body)
    except ValueError:
        return None

    if not isinstance(oembed, dict):
        return None

    return _make(url, _clean(oembed.get('title')), '', _absolutize(response.url, _clean(oembed.get('thumbnail_url'))))


async def _load_page(url, deadline):
    response = await fetch.get(PAGE, url, deadline)
    preview = _parse(url, response)

    # A crawler gets the same image or file, so only pages and refusals are worth fetching again.
    if _is_complete(preview) or (_is_ok(response) and response.content_type not in HTML_TYPES):
        return preview

    # max keeps the first of equals, so the honest fetch wins ties.
    return max([preview, _parse(url, await fetch.get(CRAWLER, url, deadline))], key=_score)


async def load(url):
    deadline = asyncio.get_running_loop().time() + TIMEOUT

    if _is_youtube(url):
        preview = await _load_youtube(url, deadline)

        if preview:
            return preview

    return await _load_page(url, deadline)
