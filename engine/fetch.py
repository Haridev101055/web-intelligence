"""
Web Intelligence — SSRF-safe network fetcher.

Every outbound request goes through :func:`validate_url` first:

* only ``http`` / ``https`` URLs are allowed,
* the hostname is resolved and **every** returned IP must be globally
  routable (private, loopback, link-local, CGNAT, multicast, reserved and
  cloud-metadata addresses are rejected),
* well-known internal hostnames (localhost, *.local, *.internal,
  metadata.google.internal …) are rejected outright,
* only normal web ports (80 / 443 / 8080 / 8443) are allowed,
* redirects are re-validated hop by hop.

It also exposes a polite ``robots.txt`` helper (:class:`RobotsPolicy`).
"""
from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

USER_AGENT = "WebIntelligenceBot/1.0 (+https://webintelligence.example/bot)"
DEFAULT_TIMEOUT = 10
DEFAULT_MAX_BYTES = 2_500_000
ALLOWED_PORTS = {None, 80, 443, 8080, 8443}

_BLOCKED_HOSTNAMES = {
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "metadata.google.internal", "metadata.goog", "instance-data",
    "metadata", "kubernetes.default", "kubernetes.default.svc",
    "host.docker.internal", "gateway.docker.internal",
}
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa", ".lan")

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://")


class FetchError(Exception):
    """A safe, user-presentable fetch failure."""


# --------------------------------------------------------------------------
# URL validation
# --------------------------------------------------------------------------
def normalize_site_url(raw: str) -> str:
    """Normalise user input like ``acme.com`` → ``https://acme.com/``."""
    raw = (raw or "").strip()
    if not raw:
        raise FetchError("Enter a website URL, e.g. example.com")
    if not _SCHEME_RE.match(raw):
        raw = "https://" + raw
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise FetchError("Only http:// and https:// website URLs are supported")
    host = (parts.hostname or "").strip().lower()
    if not host:
        raise FetchError("That does not look like a valid website URL")
    if "." not in host and host not in _BLOCKED_HOSTNAMES:
        raise FetchError("Enter a full domain name, e.g. example.com")
    try:
        port = parts.port
    except ValueError:
        raise FetchError("That URL has an invalid port")
    netloc = host + (f":{port}" if port else "")
    path = parts.path or "/"
    return urllib.parse.urlunsplit((parts.scheme.lower(), netloc, path, "", ""))


def _is_forbidden_ip(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _assert_host_allowed(hostname: str, port) -> None:
    host = hostname.strip().lower().rstrip(".")
    if not host:
        raise FetchError("The URL is missing a hostname")
    if host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise FetchError("This host is blocked for security reasons (internal / local address)")
    if host.startswith("127.") or host == "0.0.0.0" or host == "::1":
        raise FetchError("This host is blocked for security reasons (internal / local address)")
    if port not in ALLOWED_PORTS:
        raise FetchError("Blocked non-standard port — only 80 / 443 / 8080 / 8443 are allowed")

    # Literal IP?
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        if _is_forbidden_ip(literal):
            raise FetchError("This address is private or reserved — blocked for security reasons (SSRF guard)")
        return

    try:
        ascii_host = host.encode("idna").decode("ascii")
        infos = socket.getaddrinfo(ascii_host, port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("Could not resolve this domain — check the spelling of the URL")
    except OSError:
        raise FetchError("Could not resolve this domain — check the spelling of the URL")

    if not infos:
        raise FetchError("Could not resolve this domain — check the spelling of the URL")

    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr.split("%")[0])
        except ValueError:
            continue
        if _is_forbidden_ip(ip):
            raise FetchError("This host resolves to a private or internal address — blocked for security reasons (SSRF guard)")


def validate_url(url: str) -> str:
    """Validate an absolute URL against the SSRF policy. Returns the URL."""
    parts = urllib.parse.urlsplit((url or "").strip())
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise FetchError("Only http:// and https:// URLs can be fetched")
    hostname = parts.hostname
    if not hostname:
        raise FetchError("The URL is missing a hostname")
    try:
        port = parts.port
    except ValueError:
        raise FetchError("The URL has an invalid port")
    _assert_host_allowed(hostname, port)
    return url.strip()


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------
class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_url(target)  # raises FetchError on an unsafe redirect target
        return super().redirect_request(req, fp, code, msg, headers, target)


def _decode(raw: bytes, content_type: str) -> str:
    charset = ""
    m = re.search(r"charset\s*=\s*[\"']?([\w\-]+)", content_type or "", re.I)
    if m:
        charset = m.group(1)
    if not charset:
        head = raw[:4096].decode("ascii", "ignore")
        m = re.search(r"<meta[^>]+charset\s*=\s*[\"']?([\w\-]+)", head, re.I)
        if m:
            charset = m.group(1)
    for enc in filter(None, (charset, "utf-8", "latin-1")):
        try:
            return raw.decode(enc, errors="ignore")
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="ignore")


def fetch_url(url: str, timeout: float | None = None,
              max_bytes: int = DEFAULT_MAX_BYTES) -> tuple[str, dict]:
    """Fetch a public HTML page safely. Returns ``(html, headers)``."""
    url = validate_url(url)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "en-US,en;q=0.8",
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    try:
        with opener.open(request, timeout=timeout or DEFAULT_TIMEOUT) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            ctype = headers.get("content-type", "")
            low = ctype.lower()
            if low and "html" not in low and "text/" not in low and "xml" not in low:
                raise FetchError(
                    f"This URL is not a web page (content-type: {ctype.split(';')[0].strip()})")
            raw = resp.read(max_bytes + 1)[:max_bytes]
            return _decode(raw, ctype), headers
    except FetchError:
        raise
    except urllib.error.HTTPError as err:
        raise FetchError(f"The website responded with HTTP {err.code}") from err
    except urllib.error.URLError as err:
        reason = getattr(err, "reason", None) or err
        text = str(reason)
        if "timed out" in text.lower() or isinstance(reason, (TimeoutError, socket.timeout)):
            raise FetchError("The website took too long to respond") from err
        if "certificate" in text.lower() or "ssl" in text.lower():
            raise FetchError("A secure (TLS) connection to this website could not be established") from err
        if "refused" in text.lower():
            raise FetchError("The website refused the connection") from err
        raise FetchError(f"Could not reach the website: {text[:120]}") from err
    except (TimeoutError, socket.timeout):
        raise FetchError("The website took too long to respond")
    except OSError as err:
        raise FetchError(f"Network error while fetching the page: {str(err)[:120]}") from err


# --------------------------------------------------------------------------
# robots.txt
# --------------------------------------------------------------------------
def origin_of(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def fetch_robots(origin: str, timeout: float = 6.0) -> str:
    """Best-effort robots.txt download. Returns '' when unavailable."""
    try:
        url = origin.rstrip("/") + "/robots.txt"
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "text/plain,*/*;q=0.5"})
        opener = urllib.request.build_opener(_SafeRedirectHandler())
        with opener.open(request, timeout=timeout) as resp:
            raw = resp.read(512_000)
            return raw.decode("utf-8", errors="ignore")
    except Exception:
        return ""


class RobotsPolicy:
    """Tiny wrapper around urllib.robotparser with a safe default (allow)."""

    def __init__(self, text: str = "", user_agent: str = USER_AGENT):
        self.user_agent = user_agent
        self._rp = urllib.robotparser.RobotFileParser()
        self.active = bool((text or "").strip())
        if self.active:
            try:
                self._rp.parse((text or "").splitlines())
            except Exception:
                self.active = False

    @classmethod
    def for_origin(cls, origin: str, user_agent: str = USER_AGENT) -> "RobotsPolicy":
        return cls(fetch_robots(origin), user_agent)

    def can_fetch(self, url: str) -> bool:
        if not self.active:
            return True
        try:
            return self._rp.can_fetch(self.user_agent, url)
        except Exception:
            return True
