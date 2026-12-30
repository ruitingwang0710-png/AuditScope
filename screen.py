"""
screen.py - What a text may do in the browser (V6.1)
=====================================================
Streamlit shows nearly every text as Markdown, and in Markdown a picture is
fetched as soon as it is on the page. A text from outside - a remark in a
client's ledger, or what a model writes after reading one - could so carry
data to a stranger's server, without a click:

    ![](https://.../?d=<what stands in the ledger>)

A link needs a click, but it can say one thing and lead elsewhere.

First line, in the program: every message to a browser passes one place.
There (install) each field that is shown as Markdown loses its pictures, its
drawings (Mermaid can fetch pictures, too) and its links, except to the sites
the program refers to itself (OWN). It does not matter which page shows the
text or who wrote it.

Second line, in the browser: with the headers of Shield (app.py) it fetches
nothing from other places, sends nothing there and shows the program in no
other site's page. The two do not depend on each other.

literal() is for the places that show such a text: * _ $ and the like stay as
they were written.
"""
from __future__ import annotations

import functools
import re

# Sites that the program's own references lead to; nobody can collect data there.
OWN = ("www.gov.cn", "www.cac.gov.cn", "www.mof.gov.cn", "kjs.mof.gov.cn", "m.mof.gov.cn",
       "policy.mofcom.gov.cn", "std.samr.gov.cn", "www.cicpa.org.cn", "www.casc.org.cn",
       "cwe.mitre.org", "genai.owasp.org", "www.sei.cmu.edu")
# Not doi.org: whoever registers a number there decides where it leads.

# With the "/" behind it. Without one the name can go on in ways that a browser reads as a dot or
# leaves out: www.gov.cn\u3002evil.example is a computer of evil.example.
_OWN = "(?:" + "|".join(map(re.escape, OWN)) + ")/"
_OWN_WWW = "(?:" + "|".join(re.escape(h[4:]) for h in OWN if h.startswith("www.")) + ")/"


def _any(text: str) -> str:
    """A pattern for this text in every spelling that Markdown takes for it: "\\:" and "&#58;" are
    a ":", and the browser looks for addresses after it has read them so."""
    names = {":": "|colon", "/": "|sol", ".": "|period"}
    out = ""
    for c in text:
        dec, hexa = (sorted({f(ord(x)) for x in (c, c.upper())}) for f in (str, "{:x}".format))
        out += (rf"(?:{'' if c.isalpha() else r'\\?'}{re.escape(c)}|&(?:#0*(?:{'|'.join(dec)})"
                rf"|#x0*(?:{'|'.join(hexa)}){names.get(c, '')});)")
    return out


_HTTP = f"{_any('http')}(?P<s>{_any('s')}?){_any('://')}"
_WWW = f"{_any('www')}{_any('.')}"
_MAYBE = re.compile(rf"!\[|\]\(|\]:|<[a-z][a-z0-9+.\-]*:|`{{3}}|~{{3}}|{_HTTP}|{_WWW}", re.I)
_LINK = re.compile(rf"\]\((?!https?://{_OWN})", re.I)                    # [words](elsewhere)
_ANGLE = re.compile(r"(?<!\\)((?:\\\\)*)<(?=[a-z][a-z0-9+.\-]{1,31}:)", re.I)    # <scheme:...>
_WEB = re.compile(rf"(?!https?://{_OWN}){_HTTP}", re.I)
_BARE = re.compile(rf"(?!www\.{_OWN_WWW}){_WWW}", re.I)
# The first line of a block of code with a language, ```mermaid. With another backtick it is none.
_FENCE = re.compile(r"((?:\A|[\r\n])[^`~\r\n]*(?:`{3,}(?=[^`\r\n]*(?:[\r\n]|\Z))|~{3,}(?!~)))"
                    r"(?=[^\S\r\n]*[^\s\\])")


def tame(text: str, html: bool = False) -> str:
    """Markdown without pictures and drawings, and without links to other sites; the address stays
    readable (hxxps://, as security people write it). html: a text of the program's own with
    tags, where what comes from outside is escaped already."""
    if not _MAYBE.search(text):
        return text
    # What is put in must not make a mark with what stands there: www[.](...) would be a link.
    text = _WEB.sub(lambda m: f"hxxp{'s' if m['s'] else ''}://", text)
    text = _BARE.sub(r"www\\[.\\]", text)
    text = _LINK.sub(r"]\\(", text.replace("![", "!\\["))
    if not (html and "<style" in text):           # "]:" stands in the style sheets
        text = _ANGLE.sub(r"\1\\<", text.replace("]:", "]\\:"))
        text = _FENCE.sub(r"\1\\", text)          # no language begins with a backslash
    return text


def literal(text) -> str:
    """A text as it was written, for a place that shows Markdown: nothing in it has a meaning."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", str(text if text is not None else "")).replace(
        "\n", "  \n")


# A web or mail address, also without http: "资料请传到 files.example.com/up"
_ADDRESS = re.compile(
    r"https?://[^\s，。；、）)》」】\"'<>]+|www\.[^\s，。；、）)》」】\"'<>]+"
    r"|(?<![\w.+-])[a-z0-9_.+-]{1,64}@(?:[a-z0-9-]{1,63}\.){1,6}[a-z]{2,24}"
    r"|(?<![a-z0-9.-])(?:[a-z0-9-]{1,63}\.){1,6}(?:com|cn|net|org|info|biz|top|xyz|site|online|shop"
    r"|vip|club|link|live|app|dev|io|cc|ru|example)(?![a-z0-9-])(?:/[^\s，。；、）)》」】\"'<>]*)?", re.I)


def addresses(*texts) -> list[str]:
    """The web and mail addresses in some texts. For what a model wrote: it cannot reach the
    network, so an address comes from the client's records, or it is made up."""
    return list(dict.fromkeys(m for t in texts for m in _ADDRESS.findall(str(t or ""))))


# What the browser shows as Markdown, by the name of the field. The other text fields are shown as
# they are, or are not for reading; test_v61_screen.py knows them all, so that a new version of
# Streamlit cannot add one unnoticed.
SHOWN = {"body", "label", "help", "title", "text", "captions", "delta", "delta_description",
         "caption", "default_tab_label", "message"}
AS_IT_IS = {"text.body", "json.body", "html.body"}       # shown without Markdown, or not used


def _clean(part, kind: str) -> None:
    html = getattr(part, "allow_html", False)
    for field, value in part.ListFields():
        if field.type != field.TYPE_STRING or field.name not in SHOWN \
                or f"{kind}.{field.name}" in AS_IT_IS:
            continue
        if field.is_repeated:
            if any(_MAYBE.search(v) for v in value):
                tamed = [tame(v) for v in value]
                del value[:]
                value.extend(tamed)
        elif _MAYBE.search(value):
            setattr(part, field.name, tame(value, html))


def clean(msg) -> None:
    """One message to the browser (ForwardMsg), before it is sent."""
    if msg.WhichOneof("type") != "delta":
        return
    d = msg.delta
    what = d.WhichOneof("type")
    if what == "add_block":
        parts = [d.add_block]
    elif what == "new_transient":
        parts = list(d.new_transient.elements)
    else:
        parts = [d.new_element]
    for p in parts:
        if kind := p.WhichOneof("type"):
            _clean(getattr(p, kind), kind)


def install() -> None:
    """Every message of every page passes ScriptRunContext.enqueue. Once for the process; the
    page starts anew with each click."""
    from streamlit.runtime.scriptrunner_utils.script_run_context import ScriptRunContext
    send = ScriptRunContext.enqueue
    if getattr(send, "guarded", False):
        return

    @functools.wraps(send)
    def enqueue(self, msg):
        clean(msg)
        return send(self, msg)
    enqueue.guarded = True
    ScriptRunContext.enqueue = enqueue


# ----------------------------------------------------------------- the browser's own line
POLICY = {"default-src": "'self'",                    # scripts, connections, fonts: from here
          # and the one line of script in Streamlit's own page (without it: an error, no harm)
          "script-src": "'self' 'sha256-THxz9J9+wf7rhwR2YkXJoSZ13UCmYyC+3lNDv2+8ugA='",
          "img-src": "'self' data: blob:",
          "style-src": "'self' 'unsafe-inline'",      # Streamlit writes its styles into the page
          "font-src": "'self' data:",
          "worker-src": "'self' blob:",
          "frame-src": "'none'",
          "object-src": "'none'",
          "base-uri": "'none'",
          "form-action": "'self'",
          "frame-ancestors": "'none'"}                # no other page shows this one inside itself
HEADERS = {"content-security-policy": "; ".join(f"{k} {v}" for k, v in POLICY.items()),
           "x-content-type-options": "nosniff",
           "referrer-policy": "no-referrer"}


class Shield:
    """ASGI middleware: the headers above on every answer."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def with_headers(message):
            if message["type"] in ("http.response.start", "websocket.http.response.start"):
                have = [(k, v) for k, v in message.get("headers", ())
                        if k.decode("latin-1").lower() not in HEADERS]
                message = {**message, "headers": have + [
                    (k.encode(), v.encode()) for k, v in HEADERS.items()]}
            await send(message)
        await self.app(scope, receive, with_headers if scope["type"] in ("http", "websocket")
                       else send)
