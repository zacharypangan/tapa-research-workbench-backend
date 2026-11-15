"""Download explicitly supplied PDFs without letting the network choose an unsafe target."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
from tempfile import TemporaryDirectory
from threading import Timer
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import ArrayObject

from scripts.tapa_web_pilot.core import REDIRECT_CODES, ROBOTS_POLICY, USER_AGENT, RobotsRules

MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024
MAX_HOPS = 6  # five redirects followed by the final request
TOTAL_SECONDS = 120.0
SOCKET_SECONDS = 12.0
MAX_CRAWL_DELAY = 60.0
PDF_TYPES = {"application/pdf", "application/octet-stream", "binary/octet-stream"}
_FORMAT = "turmeric-pdf-capture/1"
_PDF_HEADER = re.compile(rb"^%PDF-[0-9]\.[0-9](?:\r|\n)")
_ROBOTS_DIRECTIVE = re.compile(r"^(?:user-agent|sitemap)\s*:", re.IGNORECASE)


class CaptureError(ValueError):
    """A stable failure code and the provenance recorded before capture stopped."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.receipt: dict = {}


def _normal_path(path: str) -> str:
    # Match the same effective path in the request and the robots policy. In
    # particular a disguised traversal must not turn /public/ into /private/.
    path = path or "/"
    segments = []
    for item in path.split("/")[1:]:
        dotted = re.sub(r"%2e", ".", item, flags=re.IGNORECASE)
        if dotted == ".":
            continue
        if dotted == "..":
            if segments:
                segments.pop()
            continue
        segments.append(item)
    normalized = "/" + "/".join(segments)
    if dotted in {".", ".."} and not normalized.endswith("/"):
        normalized += "/"
    return normalized


def _https_url(value: str) -> str:
    if (
        not isinstance(value, str) or not value or len(value) > 8192
        or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c == "\\" for c in value)
        or re.search(r"%(?![0-9a-f]{2})", value, re.IGNORECASE)
    ):
        raise CaptureError("invalid_url")
    try:
        url = urlsplit(value)
        if (
            url.scheme != "https" or not url.hostname or "%" in url.hostname
            or url.username is not None or url.password is not None
            or url.port not in (None, 443)
        ):
            raise CaptureError("public_https_required")
        host = url.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if len(host) > 253 or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in host.split(".")
            ):
                raise CaptureError("invalid_url_host") from None
            authority = host
        else:
            authority = f"[{address}]" if address.version == 6 else str(address)
        path = quote(_normal_path(url.path), safe="/!$&'()*+,;=:@%~-._")
        query = quote(url.query, safe="/?!$&'()*+,;=:@%~-._")
        normalized = urlunsplit(("https", authority, path, query, ""))
        # urlunsplit drops a bare query delimiter; robots rules can target it.
        if "?" in value.split("#", 1)[0] and not query:
            normalized += "?"
        return normalized
    except CaptureError:
        raise
    except (UnicodeError, ValueError):
        raise CaptureError("invalid_url") from None


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CaptureError("download_time_limit")
    return remaining


_IPV6_TRANSLATION = tuple(ipaddress.IPv6Network(block) for block in (
    "64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16",
))


def _public_addresses(host: str) -> list[str]:
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(ipaddress.ip_address(entry[4][0]) for entry in found))
        except (OSError, ValueError):
            raise CaptureError("dns_unavailable") from None
    if not addresses or any(
        not addr.is_global or addr.is_multicast or addr.is_reserved
        or (addr.version == 6 and (
            addr.ipv4_mapped is not None or addr.is_site_local
            or any(addr in block for block in _IPV6_TRANSLATION)
        ))
        for addr in addresses
    ):
        raise CaptureError("nonpublic_address")
    return [str(addr) for addr in addresses]


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Dial the checked IP while retaining hostname verification and TLS SNI."""

    def __init__(self, host: str, address: str, *, timeout: float, context: ssl.SSLContext):
        super().__init__(host, port=443, timeout=timeout, context=context)
        self.address = address
        self.tls_context = context

    def connect(self):
        sock = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self.tls_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _break_socket(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


@contextmanager
def _request(url: str, deadline: float, context: ssl.SSLContext):
    """Resolve/check again for every hop and never use proxy or cookie state."""
    parts = urlsplit(url)
    addresses = _public_addresses(parts.hostname)
    # Most repositories offer both families, but an IPv6 route is not always
    # available. Each attempted address has already passed the same guard.
    conn = None
    for address in addresses:
        conn = _PinnedHTTPS(parts.hostname, address, timeout=min(SOCKET_SECONDS, _remaining(deadline)),
                            context=context)
        try:
            conn.connect()
            break
        except (OSError, http.client.HTTPException):
            conn.close()
            conn = None
    if conn is None:
        raise CaptureError("network_error")
    timer = None
    try:
        timer = Timer(_remaining(deadline), _break_socket, args=(conn.sock,))
        timer.daemon = True
        timer.start()
        target = parts.path + ("?" + parts.query if "?" in url else "")
        conn.request("GET", target, headers={
            "Host": parts.netloc,
            "User-Agent": USER_AGENT,
            "Accept": "application/pdf, application/octet-stream, text/plain",
            "Accept-Encoding": "identity",
            "Connection": "close",
        })
        with conn.getresponse() as response:
            _remaining(deadline)
            yield response
    except (OSError, http.client.HTTPException):
        _remaining(deadline)
        raise CaptureError("network_error") from None
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()


def _header(response, name: str, *, default: str | None = None) -> str | None:
    values = response.headers.get_all(name, [])
    if len(values) > 1:
        raise CaptureError("ambiguous_response_header")
    return values[0] if values else default


def _chunks(response, maximum: int, deadline: float):
    if _header(response, "Content-Encoding", default="identity").lower() != "identity":
        raise CaptureError("unsupported_content_encoding")
    length = _header(response, "Content-Length")
    transfer = _header(response, "Transfer-Encoding")
    if transfer is not None and (transfer.strip().lower() != "chunked" or length is not None):
        raise CaptureError("ambiguous_transfer_framing")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,15}", length):
            raise CaptureError("invalid_content_length")
        length = int(length)
        if length > maximum:
            raise CaptureError("response_too_large")
    total = 0
    while True:
        _remaining(deadline)
        chunk = response.read1(min(65536, maximum + 1 - total))
        _remaining(deadline)
        if not chunk:
            break
        total += len(chunk)
        if total > maximum:
            raise CaptureError("response_too_large")
        yield chunk
    if length is not None and total != length:
        raise CaptureError("incomplete_response")


def _media_type(response) -> str:
    return _header(response, "Content-Type", default="").split(";", 1)[0].strip().lower()


def _redirect(url: str, response, seen: set[str]) -> str:
    location = _header(response, "Location")
    if not location:
        raise CaptureError("redirect_location_missing")
    target = _https_url(urljoin(url, location))
    if target in seen:
        raise CaptureError("redirect_loop")
    seen.add(target)
    return target


class _Capture:
    def __init__(self, receipt: dict):
        self.receipt = receipt
        self.context = ssl.create_default_context()
        self.deadline = time.monotonic() + TOTAL_SECONDS
        self.robots_cache: dict[str, RobotsRules] = {}
        self.last_request: dict[str, float] = {}

    @contextmanager
    def fetch(self, url: str, delay: float = 0.0):
        origin = urlsplit(url).netloc
        elapsed = time.monotonic() - self.last_request.get(origin, float("-inf"))
        wait = max(1.0, delay) - elapsed
        if wait > 0:
            if wait >= _remaining(self.deadline):
                raise CaptureError("download_time_limit")
            time.sleep(wait)
        self.last_request[origin] = time.monotonic()
        with _request(url, self.deadline, self.context) as response:
            yield response

    def permit(self, source: str) -> float:
        origin = urlsplit(source).netloc
        if origin not in self.robots_cache:
            audit = {"origin": "https://" + origin, "hops": []}
            self.receipt["robots"].append(audit)
            current = audit["origin"] + "/robots.txt"
            seen = {current}
            try:
                for _ in range(MAX_HOPS):
                    with self.fetch(current) as response:
                        audit["hops"].append({"url": current, "http_status": response.status})
                        if response.status in REDIRECT_CODES:
                            current = _redirect(current, response, seen)
                            continue
                        rules = RobotsRules()
                        if response.status == 404:
                            audit["status"] = "missing"
                        elif response.status == 200:
                            if _media_type(response) != "text/plain":
                                raise CaptureError("robots_invalid_content_type")
                            data = b"".join(_chunks(response, MAX_ROBOTS_BYTES, self.deadline))
                            try:
                                if b"\x00" in data:
                                    raise ValueError("robots contains NUL")
                                lines = data.decode("utf-8-sig").splitlines()
                                policy = [line.split("#", 1)[0].strip() for line in lines]
                                if any(policy) and not any(_ROBOTS_DIRECTIVE.match(line) for line in policy):
                                    raise ValueError("robots response is not a policy")
                                rules.parse(lines)
                            except (UnicodeError, ValueError):
                                raise CaptureError("robots_invalid_rules") from None
                            audit.update(status="available", sha256=hashlib.sha256(data).hexdigest())
                        else:
                            raise CaptureError(f"robots_unavailable_http_{response.status}")
                        self.robots_cache[origin] = rules
                        break
                else:
                    raise CaptureError("robots_redirect_limit")
            except CaptureError as error:
                audit.update(status="unavailable", error=error.code)
                if error.code.startswith("robots_"):
                    raise
                raise CaptureError("robots_unavailable_" + error.code) from None

        rules = self.robots_cache[origin]
        if not rules.can_fetch(USER_AGENT, source):
            raise CaptureError("robots_disallowed")
        delay = rules.crawl_delay(USER_AGENT) or 0.0
        if delay > MAX_CRAWL_DELAY:
            raise CaptureError("robots_crawl_delay_exceeds_budget")
        return delay

    def download(self, source: str, temporary: Path) -> tuple[str, int]:
        current = source
        seen = {current}
        for _ in range(MAX_HOPS):
            delay = self.permit(current)
            with self.fetch(current, delay) as response:
                self.receipt["redirects"].append({"url": current, "http_status": response.status})
                if response.status in REDIRECT_CODES:
                    current = _redirect(current, response, seen)
                    continue
                if response.status != 200:
                    code = "access_restricted" if response.status in {401, 403, 429} else "download"
                    raise CaptureError(f"{code}_http_{response.status}")
                media = _media_type(response)
                if media not in PDF_TYPES:
                    raise CaptureError("unsupported_media_type")
                digest = hashlib.sha256()
                count = 0
                with temporary.open("xb") as target:
                    temporary.chmod(0o600)
                    for chunk in _chunks(response, MAX_PDF_BYTES, self.deadline):
                        digest.update(chunk)
                        target.write(chunk)
                        count += len(chunk)
                self.receipt.update(final_url=current, media_type=media)
                return digest.hexdigest(), count
        raise CaptureError("redirect_limit")


def _pdf_pages(path: Path, size: int) -> int:
    """Reject malformed, mislabeled, truncated, and unreadable source files."""
    try:
        with path.open("rb") as stream:
            if not _PDF_HEADER.match(stream.read(16)):
                raise CaptureError("invalid_pdf_signature")
            stream.seek(max(0, size - 1024))
            if not stream.read().rstrip(b"\x00\t\r\n\x0c ").endswith(b"%%EOF"):
                raise CaptureError("incomplete_pdf")
            stream.seek(0)
            reader = PdfReader(stream, strict=True)
            if reader.is_encrypted:
                raise CaptureError("encrypted_pdf")
            # Resolve the page tree enough to ensure this is a document without
            # decompressing every page or rendering untrusted remote content.
            root = reader.root_object
            tree = root["/Pages"]
            count = tree["/Count"]
            if not isinstance(count, int) or count < 1:
                raise CaptureError("invalid_pdf_pages")
            for _ in range(32):
                if tree.get("/Type") != "/Pages":
                    raise CaptureError("invalid_pdf_structure")
                children = tree["/Kids"]
                if not isinstance(children, ArrayObject) or not children:
                    raise CaptureError("invalid_pdf_structure")
                tree = children[0].get_object()
                if tree.get("/Type") == "/Page":
                    break
            else:
                raise CaptureError("invalid_pdf_structure")
            return int(count)
    except (PdfReadError, AttributeError, KeyError, TypeError, RecursionError):
        raise CaptureError("invalid_pdf_structure") from None


def capture_pdf(url: str, destination: Path, *, expected_sha256: str | None = None) -> dict:
    """Capture one PDF or raise CaptureError with a machine-readable receipt.

    The output parent directory must already exist. An existing destination
    is never replaced. A successful capture does not establish reuse rights.
    Source URLs in receipts should be treated as local metadata.
    """
    receipt = {
        "schema": _FORMAT, "status": "failed", "requested_url": url, "final_url": None,
        "retrieved_at": None, "robots_policy": ROBOTS_POLICY, "robots": [], "redirects": [],
    }
    try:
        if expected_sha256 is not None and (
            not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256)
        ):
            raise CaptureError("invalid_expected_sha256")
        if os.path.lexists(destination):
            raise CaptureError("destination_exists")
        source = _https_url(url)
        with TemporaryDirectory(prefix=".pdf-capture-", dir=destination.parent) as folder:
            temporary = Path(folder) / "source.pdf"
            sha, size = _Capture(receipt).download(source, temporary)
            if expected_sha256 is not None and sha != expected_sha256.lower():
                raise CaptureError("checksum_mismatch")
            pages = _pdf_pages(temporary, size)
            try:
                os.link(temporary, destination)
            except FileExistsError:
                raise CaptureError("destination_exists") from None
        receipt.update(status="downloaded", retrieved_at=datetime.now(timezone.utc).isoformat(),
                       sha256=sha, bytes=size, pages=pages, destination=str(destination))
        return receipt
    except (CaptureError, OSError) as error:
        if not isinstance(error, CaptureError):
            error = CaptureError("output_io_error")
        receipt.update(error=error.code, retrieved_at=datetime.now(timezone.utc).isoformat())
        error.receipt = receipt
        raise error from None
