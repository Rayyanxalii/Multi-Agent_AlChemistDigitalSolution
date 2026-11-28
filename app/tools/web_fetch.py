"""Tool for Agent 1: download reference URLs and turn them into plain text.

The Researcher grounds its facts in this text instead of guessing, which is
the main defence against made-up statistics.
"""

import ipaddress
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

MAX_DOWNLOAD_BYTES = 2_000_000
MAX_REDIRECTS = 5
# We identify honestly as a bot. Sites that block bots (e.g. Wikipedia returns
# 403) are reported as a failed source and the pipeline continues without them.
REQUEST_HEADERS = {
    "User-Agent": "MultiAgentSEOContentEngine/1.0 (reference URL fetcher)",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}
# Enough context for the LLM without blowing Groq's per-minute token budget.
MAX_TEXT_CHARS = 6_000
TIMEOUT_SECONDS = 10
SKIPPED_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside"}


@dataclass
class FetchedPage:
    url: str
    ok: bool
    title: str = ""
    text: str = ""
    error: str = ""


class _TextExtractor(HTMLParser):
    """Collects visible text, skipping menus, scripts and other page chrome."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in SKIPPED_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        if self._in_title:
            self.title += text
        elif not self._skip_depth:
            self.parts.append(text)


def _is_public_host(hostname: str) -> bool:
    """Block internal addresses so a deployed app can't be used to probe the
    server's own network (a server-side request forgery attack)."""
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(hostname, None)}
    except socket.gaierror:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def _check_url(url: str) -> str:
    """Return an error message if the URL is not safe to request, else ""."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "Only http/https URLs are supported"
    if not _is_public_host(parsed.hostname):
        return "Host is not a public address"
    return ""


def fetch_page(url: str) -> FetchedPage:
    current_url = url
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False, headers=REQUEST_HEADERS) as client:
            # Redirects are followed by hand so every hop is re-checked; this
            # stops a public URL from bouncing us to an internal address.
            for _ in range(MAX_REDIRECTS + 1):
                problem = _check_url(current_url)
                if problem:
                    return FetchedPage(url, ok=False, error=problem)
                response = client.get(current_url)
                if not response.is_redirect:
                    break
                current_url = str(response.next_request.url)
            else:
                return FetchedPage(url, ok=False, error="Too many redirects")
    except httpx.HTTPError as error:
        return FetchedPage(url, ok=False, error=f"Download failed: {error}")

    if response.status_code != 200:
        return FetchedPage(url, ok=False, error=f"HTTP {response.status_code}")
    if "html" not in response.headers.get("content-type", ""):
        return FetchedPage(url, ok=False, error="Not an HTML page")

    extractor = _TextExtractor()
    extractor.feed(response.text[:MAX_DOWNLOAD_BYTES])
    text = " ".join(extractor.parts)
    if len(text) < 200:
        return FetchedPage(url, ok=False, error="Page has too little readable text")
    return FetchedPage(url, ok=True, title=extractor.title, text=text[:MAX_TEXT_CHARS])


def fetch_pages(urls: list[str]) -> list[FetchedPage]:
    # One bad URL must not stop the run, so each is handled on its own.
    return [fetch_page(url) for url in urls]
