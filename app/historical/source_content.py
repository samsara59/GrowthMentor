"""Shared decoding for the V1.3 historical source preparation and repair jobs."""
import html
import re
from html.parser import HTMLParser


class VisibleText(HTMLParser):
    break_on_start = False
    BLOCKS = {"p", "div", "br", "li", "h1", "h2", "h3", "tr", "section"}
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "form"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in self.SKIP:
            self.skip_depth += 1
        if self.break_on_start and not self.skip_depth and tag.lower() in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        if not self.skip_depth and tag.lower() in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            self.parts.append(data.strip() + " ")

    def text(self):
        raw = html.unescape("".join(self.parts))
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n\s*\n+", "\n\n", raw)
        return raw.strip()


def extract_content(data: bytes, content_type: str, url: str, *, extract_pdf, parser_cls, probe_size: int):
    if data.startswith(b"%PDF-") or "pdf" in content_type.lower() or url.lower().split("?", 1)[0].endswith(".pdf"):
        return extract_pdf(data), "pdf"
    match = re.search(r"charset=([A-Za-z0-9._-]+)", content_type, re.I)
    decoded = data.decode(match.group(1) if match else "utf-8", errors="replace")
    prefix = decoded[:probe_size].lower()
    if "<html" in prefix or "<!doctype" in prefix:
        parser = parser_cls()
        parser.feed(decoded)
        return parser.text(), "html"
    return decoded.strip(), "text"
