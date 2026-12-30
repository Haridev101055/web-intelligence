"""
Web Intelligence — HTML parsing layer.

Turns raw HTML into a :class:`Page` object consumed by ``engine.extract``:

    url, title, description, visible text, headings, content blocks,
    links (anchor text + nav flag), addresses, OpenGraph / Twitter meta,
    generator, scripts, stylesheets and images.

Also exposes the JSON-LD helpers ``iter_jsonld_nodes`` and ``ld_types``.
"""
from __future__ import annotations

import html as _html
import json
import re
from html.parser import HTMLParser

_WS = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------
_LD_RE = re.compile(
    r"<script\b[^>]*type\s*=\s*[\"']application/ld\+json[^>]*>(.*?)</script\s*>",
    re.IGNORECASE | re.DOTALL,
)


def iter_jsonld_nodes(pages):
    """Yield every JSON-LD node on the given pages (lists and @graph flattened)."""
    for page in pages:
        for raw in _LD_RE.findall(page.html or ""):
            text = raw.strip()
            text = re.sub(r"^\s*<!--\s*", "", text)
            text = re.sub(r"\s*-->\s*$", "", text)
            data = None
            for candidate in (text, _html.unescape(text)):
                try:
                    data = json.loads(candidate)
                    break
                except (json.JSONDecodeError, ValueError):
                    continue
            if data is None:
                continue
            queue = [data]
            while queue:
                node = queue.pop(0)
                if isinstance(node, list):
                    queue.extend(node)
                elif isinstance(node, dict):
                    yield node
                    graph = node.get("@graph")
                    if isinstance(graph, list):
                        queue.extend(graph)


def ld_types(node) -> list[str]:
    """Return a node's @type as a list of strings."""
    if not isinstance(node, dict):
        return []
    t = node.get("@type", [])
    if isinstance(t, str):
        return [t]
    if isinstance(t, list):
        return [x for x in t if isinstance(x, str)]
    return []


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------
class Page:
    """A parsed web page."""

    def __init__(self, url: str, html: str, page_type: str = "other"):
        self.url = url
        self.html = html or ""
        self.page_type = page_type

        self.title = ""
        self.description = ""
        self.lang = ""
        self.text = ""
        self.headings: list[dict] = []   # [{"tag": "h2", "text": "..."}]
        self.blocks: list[str] = []      # leaf content blocks, in document order
        self.links: list[dict] = []      # [{"href", "text", "nav"}]
        self.addresses: list[str] = []   # <address> element text
        self.og: dict = {}
        self.twitter: dict = {}
        self.generator = ""
        self.scripts: list[str] = []
        self.stylesheets: list[str] = []
        self.images: list[dict] = []     # [{"src", "alt"}]

        self._parse()

    # -- parsing ---------------------------------------------------------
    def _parse(self) -> None:
        parser = _PageParser(self)
        try:
            parser.feed(self.html)
            parser.close()
        except Exception:
            # HTMLParser is tolerant, but never let malformed markup kill a crawl.
            pass
        parser.finalize()
        self.title = _clean(self.title)
        self.description = _clean(self.description)
        self.text = _clean(self.text)

    # -- helpers used by extractors ---------------------------------------
    def mailto_links(self) -> list[str]:
        out = []
        for link in self.links:
            href = link.get("href", "")
            if href.lower().startswith("mailto:"):
                addr = href[7:].split("?", 1)[0].strip()
                if addr:
                    out.append(addr)
        return out

    def tel_links(self) -> list[str]:
        out = []
        for link in self.links:
            href = link.get("href", "")
            if href.lower().startswith("tel:"):
                num = href[4:].strip()
                if num:
                    out.append(num)
        return out

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Page {self.page_type} {self.url!r} title={self.title[:40]!r}>"


# --------------------------------------------------------------------------
# HTML parser
# --------------------------------------------------------------------------
_SKIP_TAGS = {
    "script", "style", "noscript", "template", "svg", "iframe",
    "object", "embed", "canvas", "math",
}
_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
    "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "cite", "code", "em", "i", "label", "mark",
    "q", "s", "small", "span", "strong", "sub", "sup", "time", "u", "var",
}
_NAV_TAGS = {"nav", "header"}


class _PageParser(HTMLParser):
    def __init__(self, page: Page):
        super().__init__(convert_charrefs=True)
        self.page = page

        self._skip_depth = 0
        self._nav_depth = 0
        self._in_title = False
        self._address_depth = 0
        self._address_buf: list[str] = []

        self._buf: list[str] = []        # current inline-text run
        self._blocks: list[str] = []     # flushed content blocks
        self._text_parts: list[str] = []

        self._heading: dict | None = None
        self._link: dict | None = None

    # -- buffering ---------------------------------------------------------
    def _flush(self) -> None:
        text = _clean("".join(self._buf))
        self._buf = []
        if len(text) >= 2 and any(ch.isalnum() for ch in text):
            if not self._blocks or self._blocks[-1] != text:
                self._blocks.append(text)
        self._text_sep()

    def _text_sep(self) -> None:
        """Keep visible-text chunks from different elements separated."""
        if self._text_parts and not self._text_parts[-1].endswith((" ", "\n", "\t")):
            self._text_parts.append(" ")

    def _need_space(self, prev_char: str) -> bool:
        return bool(prev_char) and (prev_char.isalnum() or prev_char in ".,;:!?)%")

    # -- events --------------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = {k.lower(): (v or "") for k, v in attrs}

        if tag in _SKIP_TAGS:
            if self._skip_depth == 0 and tag == "script":
                src = a.get("src", "").strip()
                if src:
                    self.page.scripts.append(src)
            self._skip_depth += 1
            return
        if self._skip_depth:
            return

        if tag == "title":
            self._in_title = True
            return

        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            content = a.get("content", "")
            if not name or not content:
                return
            if name == "description" and not self.page.description:
                self.page.description = content
            elif name.startswith("og:"):
                self.page.og.setdefault(name[3:], content)
            elif name.startswith("twitter:"):
                self.page.twitter.setdefault(name[8:], content)
            elif name == "generator":
                self.page.generator = content
            return

        if tag == "html":
            if a.get("lang"):
                self.page.lang = a["lang"]
            return

        if tag == "link":
            rel = a.get("rel", "").lower()
            href = a.get("href", "").strip()
            if "stylesheet" in rel and href:
                self.page.stylesheets.append(href)
            elif "canonical" in rel and href:
                self.page.og.setdefault("canonical", href)
            return

        if tag == "img":
            self.page.images.append({"src": a.get("src", ""), "alt": a.get("alt", "")})
            return

        # -- navigation context -------------------------------------------
        if tag in _NAV_TAGS:
            self._nav_depth += 1
            self._flush()
            return

        # -- links ---------------------------------------------------------
        if tag == "a":
            href = a.get("href", "").strip()
            if href and not href.lower().startswith("javascript:"):
                link = {"href": href, "text": "", "nav": self._nav_depth > 0}
                self.page.links.append(link)
                self._link = link
            if self._buf and self._need_space(self._buf[-1][-1:]):
                self._buf.append(" ")
            self._text_sep()
            return

        # -- headings --------------------------------------------------------
        if tag in _HEADING_TAGS:
            self._flush()
            if self._heading is not None:  # malformed nested heading
                self._close_heading()
            self._heading = {"tag": tag, "text": ""}
            return

        # -- addresses ---------------------------------------------------------
        if tag == "address":
            self._flush()
            self._address_depth += 1
            self._address_buf = []
            return

        # -- block boundaries ---------------------------------------------------
        if tag in _BLOCK_TAGS:
            self._flush()
            return

        # -- inline elements: keep words separated ---------------------------
        if tag in _INLINE_TAGS:
            if self._buf and self._need_space(self._buf[-1][-1:]):
                self._buf.append(" ")
            self._text_sep()
            return

    def handle_startendtag(self, tag, attrs):
        # <br/>, <img/>, <meta/> … behave like start + immediate end.
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return

        if tag == "title":
            self._in_title = False
            return

        if tag == "a":
            if self._link is not None:
                self._link["text"] = _clean(self._link["text"])
                self._link = None
            return

        if tag in _NAV_TAGS:
            if self._nav_depth:
                self._nav_depth -= 1
            self._flush()
            return

        if tag in _HEADING_TAGS:
            self._flush()
            self._close_heading()
            return

        if tag == "address":
            self._flush()
            if self._address_depth:
                self._address_depth -= 1
            text = _clean("".join(self._address_buf))
            if text:
                self.page.addresses.append(text)
            self._address_buf = []
            return

        if tag in _BLOCK_TAGS:
            self._flush()
            return

    def handle_data(self, data):
        if self._skip_depth or not data:
            return
        if self._in_title:
            self.page.title += data
            return

        # Never glue two text runs from different elements together
        # ("psf@python.org" + "Python" must not become "psf@python.orgpython").
        if self._text_parts and self._text_parts[-1][-1:].isalnum() and data[:1].isalnum():
            self._text_parts.append(" ")
        self._text_parts.append(data)
        if self._address_depth:
            self._address_buf.append(data)
        if self._heading is not None:
            self._heading["text"] += data
        if self._link is not None:
            self._link["text"] += data
        # Site chrome (menus in <nav>/<header>) stays in page.text and page.links
        # (the `nav` flag), but never becomes a content block — otherwise menu
        # labels like "About" or "Partners" pollute relationship extraction.
        if self._nav_depth == 0:
            if self._buf and self._buf[-1][-1:].isalnum() and data[:1].isalnum():
                self._buf.append(" ")
            self._buf.append(data)

    # -- completion ------------------------------------------------------------
    def _close_heading(self) -> None:
        if self._heading is None:
            return
        text = _clean(self._heading["text"])
        if text:
            self.page.headings.append({"tag": self._heading["tag"], "text": text})
        self._heading = None

    def finalize(self) -> None:
        self._flush()
        self._close_heading()
        if self._address_depth and self._address_buf:
            text = _clean("".join(self._address_buf))
            if text:
                self.page.addresses.append(text)
            self._address_buf = []

        self.page.blocks = self._blocks[:500]
        self.page.text = "".join(self._text_parts)
        for link in self.page.links:
            if not link.get("text"):
                link["text"] = ""
