"""Read a job post from a URL the user pasted.

Only public http(s) addresses are fetched (no localhost or private networks, checked on every
redirect), responses are size-capped, and nothing is crawled beyond the one page. Many job
boards embed the post as schema.org JobPosting JSON-LD, which is used when present because it
works even for pages that render the rest with JavaScript."""
import html
import ipaddress
import json
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

# Job boards that block automated reading (LinkedIn answers bots with HTTP 999). Their terms forbid
# scraping, so these links are refused up front and the user is asked to paste the text instead.
BLOCKED_SITES = {"linkedin.com": "LinkedIn", "indeed.com": "Indeed", "glassdoor.com": "Glassdoor",
                 "glassdoor.co.in": "Glassdoor", "naukri.com": "Naukri", "ziprecruiter.com": "ZipRecruiter",
                 "monster.com": "Monster"}

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 4
TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (compatible; AIRES-prep/1.0; reads one job post on the user's request)"


class FetchError(RuntimeError):
    pass


def _check_public(url: str) -> None:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("Only http(s) links work.")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as e:
        raise FetchError("That site couldn't be found.") from e
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise FetchError("That address isn't a public website.")


def blocked_site(url: str) -> str | None:
    """The job board's name if `url` is on a site that blocks automated reading."""
    host = (urlparse(url.strip()).hostname or "").lower()
    for domain, name in BLOCKED_SITES.items():
        if host == domain or host.endswith("." + domain) or (domain == "indeed.com" and ".indeed." in f".{host}"):
            return name
    return None


def fetch_job_post(url: str) -> tuple[str, str]:
    """Return (title, text) of the job post at url."""
    url = url.strip()
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _check_public(url)
            try:
                with client.stream("GET", url) as res:
                    if res.is_redirect and res.headers.get("location"):
                        url = urljoin(url, res.headers["location"])
                        continue
                    if res.status_code in (401, 403, 429, 999):
                        raise FetchError("The site blocked automatic reading. Paste the job text instead.")
                    if res.status_code >= 400:
                        raise FetchError(f"The page returned an error ({res.status_code}).")
                    ctype = res.headers.get("content-type", "")
                    if "html" not in ctype and "text/plain" not in ctype:
                        raise FetchError("That link isn't a web page.")
                    body = bytearray()
                    for piece in res.iter_bytes():
                        body.extend(piece)
                        if len(body) > MAX_BYTES:
                            break
                    page = body.decode(res.encoding or "utf-8", errors="replace")
            except httpx.HTTPError as e:
                raise FetchError("Couldn't load that page.") from e
            title, text = _from_json_ld(page) or _visible_text(page)
            if len(text) < 200:
                raise FetchError("Couldn't find the job description on that page. Paste the text instead.")
            return title, text
    raise FetchError("Too many redirects.")


def _from_json_ld(page: str) -> tuple[str, str] | None:
    for raw in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if isinstance(item, dict) and "JobPosting" in str(item.get("@type", "")) and item.get("description"):
                org = item.get("hiringOrganization") or {}
                company = org.get("name", "") if isinstance(org, dict) else ""
                title = " at ".join(p for p in (item.get("title", ""), company) if p)
                return title, _visible_text(html.unescape(item["description"]))[1]
    return None


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "button", "iframe"}
    BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def _visible_text(page: str) -> tuple[str, str]:
    parser = _TextParser()
    parser.feed(page)
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in "".join(parser.parts).splitlines()]
    text = "\n".join(line for line in lines if line and line != "-")
    return parser.title.strip()[:200], text[:20000]
