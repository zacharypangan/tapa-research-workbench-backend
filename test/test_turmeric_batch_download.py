"""Offline cases for the PDF capture entry point and its outbound network boundary."""

from contextlib import contextmanager
from email.message import Message
import hashlib
import io
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from pypdf import PdfWriter

from scripts.turmeric_intake import batch_download as download


def _pdf():
    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=32, height=48)
    writer.write(pdf)
    return pdf.getvalue()


class _Response(io.BytesIO):
    def __init__(self, status=200, body=b"", **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


class CapturePdfTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.destination = Path(folder) / "original.pdf"
        self.urls = []
        self.routes = {
            "https://example.org/robots.txt": lambda: _Response(
                body=b"User-agent: *\nAllow: /\n", Content_Type="text/plain; charset=utf-8"
            ),
            "https://example.org/original.pdf": lambda: _Response(body=_pdf(), Content_Type="application/pdf"),
        }
        self.enterContext(patch.object(download, "_request", new=self.request))
        self.enterContext(patch.object(download.time, "sleep"))

    @contextmanager
    def request(self, url, deadline, tls_context):
        self.urls.append(url)
        with self.routes[url]() as response:
            yield response

    def test_capture_records_pdf_hash_and_each_redirect_origin(self):
        self.routes.update({
            "https://example.org/original.pdf": lambda: _Response(302, Location="https://cdn.org/actual"),
            "https://cdn.org/robots.txt": lambda: _Response(404),
            "https://cdn.org/actual": lambda: _Response(body=_pdf(), Content_Type="application/octet-stream"),
        })
        sha = hashlib.sha256(_pdf()).hexdigest()
        receipt = download.capture_pdf(
            "https://example.org/original.pdf", self.destination, expected_sha256=sha.upper(),
        )
        self.assertEqual(receipt["status"], "downloaded")
        self.assertEqual(receipt["sha256"], sha)
        self.assertEqual(receipt["pages"], 1)
        self.assertEqual(receipt["final_url"], "https://cdn.org/actual")
        self.assertEqual([r["status"] for r in receipt["robots"]], ["available", "missing"])
        self.assertEqual([r["http_status"] for r in receipt["redirects"]], [302, 200])
        self.assertEqual(self.urls, ["https://example.org/robots.txt", "https://example.org/original.pdf",
                                     "https://cdn.org/robots.txt", "https://cdn.org/actual"])
        self.assertEqual(self.destination.read_bytes(), _pdf())

    def assert_failure(self, code, url="https://example.org/original.pdf", **options):
        with self.assertRaises(download.CaptureError) as captured:
            download.capture_pdf(url, self.destination, **options)
        self.assertEqual(captured.exception.code, code)
        self.assertEqual(captured.exception.receipt["status"], "failed")
        self.assertEqual(list(self.destination.parent.iterdir()), [])

    def test_blocked_robots_and_synthetic_html_are_fail_closed(self):
        for code, robots_route in (
            ("robots_unavailable_http_503", lambda: _Response(503)),
            ("robots_unavailable_http_401", lambda: _Response(401)),
            ("robots_invalid_content_type", lambda: _Response(body=b"<h1>Challenge</h1>", Content_Type="text/html")),
            ("robots_disallowed", lambda: _Response(body=b"User-agent: *\nDisallow: /original.pdf\n",
                                                     Content_Type="text/plain")),
        ):
            with self.subTest(code=code):
                self.urls.clear()
                self.routes["https://example.org/robots.txt"] = robots_route
                self.assert_failure(code)
                self.assertEqual(self.urls, ["https://example.org/robots.txt"])

    def test_redirect_must_pass_new_robots_and_remain_https(self):
        original = "https://example.org/original.pdf"
        self.routes[original] = lambda: _Response(302, Location="https://cdn.org/private/scan")
        self.routes["https://cdn.org/robots.txt"] = lambda: _Response(
            body=b"User-agent: *\nDisallow: /private\n", Content_Type="text/plain",
        )
        self.assert_failure("robots_disallowed")
        self.assertEqual(self.urls, ["https://example.org/robots.txt", original, "https://cdn.org/robots.txt"])
        self.urls.clear()
        self.routes[original] = lambda: _Response(302, Location="http://cdn.org/actual")
        self.assert_failure("public_https_required")
        self.assertEqual(self.urls, ["https://example.org/robots.txt", original])

    def test_encoded_dot_path_does_not_bypass_robots(self):
        self.routes["https://example.org/robots.txt"] = lambda: _Response(
            body=b"User-agent: *\nDisallow: /private\n", Content_Type="text/plain",
        )
        self.assert_failure("robots_disallowed", "https://example.org/public/%2e%2e/private/file")
        self.assertEqual(self.urls, ["https://example.org/robots.txt"])

    def test_rejects_bad_pdf_size_and_hash_without_leftovers(self):
        src = "https://example.org/original.pdf"
        with patch.object(download, "MAX_PDF_BYTES", 16):
            self.assert_failure("response_too_large")
        self.assert_failure("checksum_mismatch", expected_sha256="0" * 64)
        self.routes[src] = lambda: _Response(body=b"%PDF-1.7\ntruncated", Content_Type="application/pdf")
        self.assert_failure("incomplete_pdf")
        self.routes[src] = lambda: _Response(body=b"%PDF-1.7\ngarbage\n%%EOF\n", Content_Type="application/pdf")
        self.assert_failure("invalid_pdf_structure")
        self.routes[src] = lambda: _Response(body=b"HTML", Content_Type="application/pdf")
        self.assert_failure("invalid_pdf_signature")

    def test_existing_paths_are_not_overwritten_or_fetched(self):
        self.destination.write_bytes(b"existing")
        with self.assertRaisesRegex(download.CaptureError, "destination_exists"):
            download.capture_pdf("https://example.org/original.pdf", self.destination)
        self.assertEqual(self.urls, [])
        self.assertEqual(self.destination.read_bytes(), b"existing")


class ConnectionBoundaryTests(unittest.TestCase):
    def test_mixed_public_and_private_dns_results_are_rejected(self):
        def row(ip):
            return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))

        with patch.object(download.socket, "getaddrinfo", return_value=[row("8.8.8.8"), row("127.0.0.1")]):
            with self.assertRaisesRegex(download.CaptureError, "nonpublic_address"):
                download._public_addresses("mixed.example")
        for ip in ("127.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1"):
            with self.subTest(ip=ip), self.assertRaisesRegex(download.CaptureError, "nonpublic_address"):
                download._public_addresses(ip)

    def test_dial_pins_resolved_numeric_ip_and_checks_requested_hostname(self):
        socket_ = Mock()
        context = Mock()
        with patch.object(download.socket, "create_connection", return_value=socket_) as dial:
            conn = download._PinnedHTTPS("example.org", "8.8.8.8", timeout=1, context=context)
            conn.connect()
        dial.assert_called_once_with(("8.8.8.8", 443), 1)
        context.wrap_socket.assert_called_once_with(socket_, server_hostname="example.org")
