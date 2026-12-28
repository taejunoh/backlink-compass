import io
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import audit, verify_links as v

PAGE = "https://publisher.example/story"
HTML = b'<html><body><a href="https://site.example/">Site</a></body></html>'


def reply(status=200, body=HTML, **headers):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status = status
    result.headers = Message()
    for name, value in {"Content-Type": "text/html", **headers}.items():
        result.headers[name] = value
    result.getheader = result.headers.get
    result.read1 = io.BytesIO(body).read1
    return result


def answer(address):
    if ":" in address:
        return socket.AF_INET6, socket.SOCK_STREAM, 0, "", (address, 443, 0, 0)
    return socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 443)


class LiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.source = self.base / "input.json"
        self.out = self.base / "check"
        self.write(PAGE)
        dns = patch.object(socket, "getaddrinfo", return_value=[answer("1.1.1.1")])
        self.dns = dns.start()
        self.addCleanup(dns.stop)
        request = patch.object(v.http.client.HTTPSConnection, "request")
        self.request = request.start()
        self.addCleanup(request.stop)
        response = patch.object(v.http.client.HTTPSConnection, "getresponse")
        self.response = response.start()
        self.addCleanup(response.stop)

    def write(self, *urls):
        self.source.write_text(json.dumps({
            "site": "site.example", "brand": "Site",
            "pages": [{"url": u, "prior_live": True} for u in urls]
        }))

    def test_cli_requires_live(self):
        proc = subprocess.run([sys.executable, "-B", v.__file__, self.source,
                               "--output", self.out], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--live", proc.stderr)
        self.assertFalse(self.out.exists())

    def test_mixed_dns_rejected(self):
        for addr in ["::1", "10.0.0.1", "127.0.0.1", "169.254.169.254", "224.0.0.1",
                     "fe80::1", "::ffff:127.0.0.1", "2002:7f00:1::", "100.64.1.1"]:
            self.dns.return_value = [answer("1.1.1.1"), answer(addr)]
            with self.subTest(addr=addr), self.assertRaises(ValueError):
                v.connection("publisher.example", 443)

    def test_pinned_address(self):
        with patch.object(socket, "socket") as mock:
            conn = v.connection("publisher.example", 443)
            conn._create_connection(("publisher.example", 443))
            mock.return_value.connect.assert_called_once_with(("1.1.1.1", 443))
            self.dns.assert_called_once()
            self.assertEqual(conn.host, "publisher.example")

    def test_private_redirect(self):
        self.dns.side_effect = [[answer("1.1.1.1")], [answer("127.0.0.1")]]
        self.response.return_value = reply(302, Location="https://other.example/path")
        row, = v.verify(self.source, self.out)["pages"]
        self.assertEqual(row["state"], "unknown")
        self.assertEqual(len(row["redirects"]), 1)
        self.request.assert_called_once()

    def test_batch_and_replay(self):
        self.write(*[PAGE + str(k) for k in range(5)])
        self.response.side_effect = [reply(301, Location="/new"), reply(),
                                     reply(body=b"<body>Updated text</body>"),
                                     reply(410), reply(403), TimeoutError()]
        report = v.verify(self.source, self.out)
        self.assertEqual(report, json.loads((self.out / "report.json").read_text()))
        self.assertEqual([p["state"] for p in report["pages"]],
                         ["live", "lost", "gone", "unknown", "unknown"])
        self.assertEqual(report["counts"]["unknown"], 2)
        self.assertEqual(report["anchors"]["BRAND"], 1)
        first = report["pages"][0]
        self.assertEqual(first["url"], PAGE + "0")
        self.assertEqual(first["final_url"], "https://publisher.example/new")
        replay = audit.audit(self.out / first["replay"])
        self.assertEqual(first["links"], replay["pages"][0]["links"])
        with self.assertRaises(FileExistsError):
            v.verify(self.source, self.out)

    def test_unreliable_body(self):
        cases = [reply(body=b"<body>Just a moment"), reply(body=b"<body><script>x</script></body>"),
                 reply(body=b"<body>Loading...<script>start()</script></body>"),
                 reply(body=b"<title>Just a moment...</title><body>hold</body>"),
                 reply(**{"Content-Length": "1000"}), reply(**{"Content-Encoding": "gzip"}),
                 reply(**{"Content-Type": "application/json"}), reply(**{"Content-Range": "x"}),
                 reply(**{"Content-Length": str(audit.MAX_BYTES + 1)}),
                 reply(302, Location="http://publisher.example/other")]
        self.write(*[PAGE + str(k) for k in range(len(cases))])
        self.response.side_effect = cases
        report = v.verify(self.source, self.out)
        self.assertEqual(report["counts"]["unknown"], len(cases))
        self.assertFalse(list(self.out.glob("*.html")))

    def test_validate_before_first_request(self):
        for bad in [PAGE, "http://host.example:99", "file:///tmp/file",
                    "https://x@bad.example", "http://host.example/\x00"]:
            self.write(PAGE, bad)
            with self.assertRaises(ValueError):
                v.verify(self.source, self.out)
        self.dns.assert_not_called()
