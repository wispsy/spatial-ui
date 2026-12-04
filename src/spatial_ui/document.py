"""Context-aware rendering for application-authored HTML document templates."""

from dataclasses import dataclass
from html import escape, unescape
from html.parser import HTMLParser
import re
from string.templatelib import Interpolation, Template
from urllib.parse import urlsplit
from uuid import uuid4

from .templates import TemplateError


@dataclass(frozen=True, slots=True)
class TrustedHTML:
    """Already trusted markup for an HTML content slot."""

    markup: str


@dataclass(frozen=True, slots=True)
class CSSValue:
    """Application-validated CSS for a style element or style attribute."""

    value: str


_ATTR = re.compile(r"""\s+([^\s"'=<>/`]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")
_TEXT_ATTRIBUTES = frozenset({'class', 'id', 'integrity', 'label', 'name', 'placeholder', 'start', 'title', 'value'})
_URL_ATTRIBUTES = frozenset({'action', 'cite', 'formaction', 'href', 'poster', 'src', 'xlink:href'})
_RAW_TEXT = frozenset({'iframe', 'noembed', 'noframes', 'plaintext', 'script', 'style', 'title', 'textarea', 'xmp'})


def _escape(value):
    return escape(str(value)).replace("&#x27;", "&#39;").replace("&quot;", "&#34;")


def _plain(value):
    if type(value) not in (str, int, float, bool):
        raise TemplateError("HTML text and attributes require scalar values")
    return str(value)


def _css(value):
    if not isinstance(value, CSSValue) or any(c in value.value for c in '<>&"\'\\\0'):
        raise TemplateError("style slots require validated CSS")
    return value.value


def _url(value):
    if value.startswith('//') or '\\' in value or any(
        c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value
    ):
        raise TemplateError("unsafe HTML URL")
    try:
        scheme = urlsplit(value).scheme.lower()
    except ValueError as error:
        raise TemplateError("invalid HTML URL") from error
    if scheme not in {'', 'http', 'https', 'mailto', 'tel'}:
        raise TemplateError("unsupported HTML URL scheme")


class _Document(HTMLParser):
    def __init__(self, marker, values):
        super().__init__(convert_charrefs=False)
        self.marker = marker
        self.values = values
        self.replacements = {}
        self.raw = None

    def replace(self, match, render):
        token = match[0]
        if token in self.replacements:
            raise TemplateError("HTML slot was recognized more than once")
        value = render(self.values[int(match[1])])
        self.replacements[token] = value
        return value

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        if self.raw is not None:
            if self.marker.search(raw):
                raise TemplateError("invalid slot in raw HTML content")
            return
        if tag in _RAW_TEXT:
            self.raw = tag
        if not self.marker.search(raw):
            return
        for match in _ATTR.finditer(raw, 1 + len(tag)):
            if not self.marker.search(match[0]):
                continue
            name, double, single, _ = match.groups()
            name = name.lower()
            quoted = double if double is not None else single
            if quoted is None or self.marker.search(name):
                raise TemplateError("HTML attribute slots require a fixed name and quotes")
            if name in _URL_ATTRIBUTES or name.startswith('data-') and name.endswith('-src'):
                attribute = unescape(quoted)
                _url(self.marker.sub(lambda slot: _plain(self.values[int(slot[1])]), attribute))
                render = _text
            elif name == 'style':
                render = _css
            elif name in _TEXT_ATTRIBUTES or name.startswith(('aria-', 'data-')):
                render = _text
            else:
                raise TemplateError(f"unsupported dynamic HTML attribute {name!r}")
            self.marker.sub(lambda slot: self.replace(slot, render), quoted)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == self.raw:
            self.raw = None

    def handle_data(self, data):
        def render(value):
            if self.raw == 'style':
                return _css(value)
            if self.raw not in (None, 'title', 'textarea'):
                raise TemplateError("slots in raw HTML content are unsupported")
            if self.raw is None and isinstance(value, TrustedHTML):
                return value.markup
            return _text(value)

        self.marker.sub(lambda slot: self.replace(slot, render), data)


def _text(value):
    return _escape(_plain(value))


def render_document(*parts: Template) -> str:
    """Render composed t-strings with text, attribute, URL and style slots.

    Template literals are authored by the application. Nested templates compose
    before context checking. TrustedHTML is inserted only as HTML content and
    is never interpreted as template source.
    """
    prefix = f'suidoc{uuid4().hex}q'
    values = []

    def fragments(template):
        if not isinstance(template, Template):
            raise TypeError("render_document() requires t-strings")
        for part in template:
            if not isinstance(part, Interpolation):
                yield part
                continue
            if part.conversion is not None or part.format_spec:
                raise TemplateError("format values before placing them in document slots")
            if isinstance(part.value, Template):
                yield from fragments(part.value)
            else:
                yield f'{prefix}{len(values)}z'
                values.append(part.value)

    source = ''.join(fragment for part in parts for fragment in fragments(part))
    marker = re.compile(prefix + r'(\d+)z')
    parser = _Document(marker, values)
    parser.feed(source)
    parser.close()
    if len(parser.replacements) != len(values):
        raise TemplateError("interpolation in an unsupported HTML context")
    return marker.sub(lambda match: parser.replacements[match[0]], source)
