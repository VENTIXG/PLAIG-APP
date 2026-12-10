"""Fetching a public URL without exposing internal networks (SSRF-hardened).

Rules
* Only ``http`` / ``https`` with a host name or public IP; no credentials in the URL; ports 80/443
  unless explicitly allowed.
* The host is resolved ONCE per request; every resolved address must be public (not private,
  loopback, link-local, multicast, reserved, unspecified, CGNAT 100.64/10, IPv6 ULA, IPv4-mapped
  private, documentation or benchmark ranges). The connection is made to that vetted address
  (TLS still verifies the certificate for the host name), so a DNS answer that changes between
  check and use (DNS rebinding) cannot redirect the connection.
* Redirects are followed manually (at most ``max_redirects``); every hop is re-validated.
* Response size is capped while streaming; content types are allow-listed; timeouts apply to
  connect and read.
* HTML is converted to text with scripts, styles, templates and comments removed. Content is
  treated strictly as data: instructions found in fetched pages are never followed.
* No cookies, no authentication, no paywall or access-control bypass: 401/402/403 responses are
  reported as ``ACCESS_RESTRICTED``.

This fetcher connects directly. Deployments whose egress must go through an HTTP proxy cannot
use it as-is; ingestion then fails with ``URL_FETCH_FAILED`` rather than silently bypassing
controls.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

FETCHER_VERSION = "safe-fetch-1"

Resolver = Callable[[str, int], list[str]]


class FetchError(Exception):
    def __init__(self, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


_EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in (
    "100.64.0.0/10", "192.0.0.0/24", "192.0.2.0/24", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
    "240.0.0.0/4", "64:ff9b::/96", "2001:db8::/32", "fc00::/7", "fe80::/10")]


def is_public_address(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or not ip.is_global):
        return False
    return not any(ip in net for net in _EXTRA_BLOCKED)


def system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


@dataclass
class FetchPolicy:
    max_bytes: int = 5 * 1024 * 1024
    timeout_seconds: float = 15.0
    max_redirects: int = 3
    allowed_ports: tuple[int, ...] = (80, 443)
    allowed_content_types: tuple[str, ...] = ("text/html", "text/plain", "application/xhtml+xml")
    user_agent: str = "AcademicGuard-SourceFetcher/1 (+source ingestion; robots respected by operator policy)"
    address_allowed: Callable[[str], bool] = is_public_address  # tests may substitute


@dataclass
class FetchResult:
    url: str  # final URL after redirects
    requested_url: str
    status: int
    content_type: str
    charset: str | None
    body: bytes
    redirects: list[str] = field(default_factory=list)
    address: str = ""


def validate_url(url: str, policy: FetchPolicy) -> tuple[str, str, int, str]:
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise FetchError("URL_SCHEME_NOT_ALLOWED", "only http and https URLs are allowed")
    if parts.username or parts.password:
        raise FetchError("URL_CREDENTIALS_NOT_ALLOWED", "URLs with embedded credentials are not allowed")
    host = parts.hostname
    if not host:
        raise FetchError("URL_INVALID", "URL has no host")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        raise FetchError("URL_INVALID", "invalid port") from None
    if port not in policy.allowed_ports:
        raise FetchError("URL_PORT_NOT_ALLOWED", "port not allowed", {"port": port})
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return scheme, host, port, path


def _resolve_public(host: str, port: int, resolver: Resolver, policy: FetchPolicy) -> str:
    try:
        ipaddress.ip_address(host)
        addrs = [host]
    except ValueError:
        try:
            addrs = resolver(host, port)
        except OSError:
            raise FetchError("URL_DNS_FAILED", "host name could not be resolved") from None
    if not addrs:
        raise FetchError("URL_DNS_FAILED", "host name could not be resolved")
    bad = [a for a in addrs if not policy.address_allowed(a)]
    if bad:
        raise FetchError("URL_ADDRESS_NOT_ALLOWED", "the host resolves to a non-public address",
                         {"addresses": bad[:4]})
    return addrs[0]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, address, timeout):
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self):
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, address, timeout, context):
        super().__init__(host, port, timeout=timeout, context=context)
        self._address = address
        self._ctx = context

    def connect(self):
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._ctx.wrap_socket(sock, server_hostname=self.host)


def fetch(url: str, policy: FetchPolicy | None = None, *, resolver: Resolver = system_resolver,
          ssl_context: ssl.SSLContext | None = None) -> FetchResult:
    policy = policy or FetchPolicy()
    ctx = ssl_context or ssl.create_default_context()
    current = url
    redirects: list[str] = []
    for _ in range(policy.max_redirects + 1):
        scheme, host, port, path = validate_url(current, policy)
        address = _resolve_public(host, port, resolver, policy)
        conn: http.client.HTTPConnection
        if scheme == "https":
            conn = _PinnedHTTPSConnection(host, port, address, policy.timeout_seconds, ctx)
        else:
            conn = _PinnedHTTPConnection(host, port, address, policy.timeout_seconds)
        try:
            conn.request("GET", path, headers={"User-Agent": policy.user_agent, "Accept": "text/html,text/plain",
                                               "Accept-Encoding": "identity", "Connection": "close"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location")
                if not loc:
                    raise FetchError("URL_FETCH_FAILED", "redirect without location")
                current = urljoin(current, loc)
                redirects.append(current)
                continue
            if resp.status in (401, 402, 403, 407, 451):
                raise FetchError("ACCESS_RESTRICTED", "the resource requires authorization or payment",
                                 {"status": resp.status})
            if resp.status != 200:
                raise FetchError("URL_FETCH_FAILED", "unexpected HTTP status", {"status": resp.status})
            ctype_full = (resp.getheader("Content-Type") or "").lower()
            ctype = ctype_full.split(";")[0].strip()
            if ctype not in policy.allowed_content_types:
                raise FetchError("URL_CONTENT_TYPE_NOT_ALLOWED", "content type not allowed", {"content_type": ctype})
            declared = resp.getheader("Content-Length")
            if declared and declared.isdigit() and int(declared) > policy.max_bytes:
                raise FetchError("URL_RESPONSE_TOO_LARGE", "response exceeds the size limit")
            chunks, total = [], 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > policy.max_bytes:
                    raise FetchError("URL_RESPONSE_TOO_LARGE", "response exceeds the size limit")
                chunks.append(chunk)
            charset = None
            if "charset=" in ctype_full:
                charset = ctype_full.split("charset=", 1)[1].split(";")[0].strip() or None
            return FetchResult(current, url, resp.status, ctype, charset, b"".join(chunks), redirects, address)
        except FetchError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise FetchError("URL_FETCH_FAILED", "connection failed", {"error": type(exc).__name__}) from None
        finally:
            conn.close()
    raise FetchError("URL_TOO_MANY_REDIRECTS", "too many redirects", {"redirects": len(redirects)})


def html_to_text(body: bytes, charset: str | None = None) -> tuple[str, dict]:
    """Visible text of an HTML document. Scripts, styles, templates, comments, hidden inputs and
    elements with the ``hidden`` attribute are dropped. Returns (text, metadata)."""
    from lxml import etree, html

    doc = html.fromstring(body, parser=html.HTMLParser(encoding=charset, remove_comments=True,
                                                       remove_pis=True, no_network=True))
    meta: dict = {}
    title = doc.findtext(".//title")
    if title:
        meta["html_title"] = " ".join(title.split())[:300]
    for el in doc.xpath("//script|//style|//noscript|//template|//iframe|//object|//embed|//svg|//head"
                        "|//*[@hidden]|//*[@aria-hidden='true']|//input[@type='hidden']"):
        el.drop_tree()
    tags = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "td", "th", "pre", "dd", "dt"}
    blocks = []
    for el in doc.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag in tags and not any(a.tag in tags for a in el.iterancestors()):
            text = " ".join("".join(el.itertext()).split())
            if text:
                blocks.append(text)
    if not blocks:
        text = " ".join(etree.tostring(doc, method="text", encoding="unicode").split())
        if text:
            blocks.append(text)
    meta["html_blocks"] = len(blocks)
    return "\n\n".join(blocks), meta
