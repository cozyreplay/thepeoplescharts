"""Optional picture lookup. Free services, no API key. Only runs when the user asks."""

import json
import re
import urllib.parse
import urllib.request

LABELS = {
    "none": "Off",
    "music": "Songs (iTunes)",
    "albums": "Albums (iTunes)",
    "books": "Books (Open Library)",
    "wikipedia": "Anything else (Wikipedia)",
}
# Seconds to wait between requests, to respect each service's limits.
PAUSE = {"music": 3.1, "albums": 3.1, "books": 1.0, "wikipedia": 0.3}
SAFE_URL = re.compile(r"^https://[^\s\"'<>()\\]+$")


def _get(url, params):
    request = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "PeoplesCharts/2.0"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def find(source, term):
    """Return an image URL, or '' if there is none. Raises OSError/ValueError if the service fails."""
    url = ""
    if source in ("music", "albums"):
        data = _get("https://itunes.apple.com/search",
                    {"term": term, "media": "music", "entity": "song" if source == "music" else "album", "limit": 1})
        if data.get("results"):
            url = data["results"][0].get("artworkUrl100", "").replace("100x100", "300x300")
    elif source == "books":
        data = _get("https://openlibrary.org/search.json", {"q": term, "fields": "cover_i", "limit": 1})
        cover = data["docs"][0].get("cover_i") if data.get("docs") else None
        if cover:
            url = f"https://covers.openlibrary.org/b/id/{int(cover)}-M.jpg"
    elif source == "wikipedia":
        data = _get("https://en.wikipedia.org/w/api.php", {
            "action": "query", "format": "json", "generator": "search", "gsrsearch": term, "gsrlimit": 1,
            "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 300, "pilicense": "any"})
        pages = data.get("query", {}).get("pages", {})
        url = next(iter(pages.values()), {}).get("thumbnail", {}).get("source", "")
    return url if SAFE_URL.match(url) else ""
