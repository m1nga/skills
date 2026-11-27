"""Offline regression checks for source binding, attribution, and report privacy."""
import io
import ipaddress
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ip_report
import local_listeners
from page_details import collect_details


TARGET = ipaddress.ip_address("1.1.1.1")
SNAPSHOT = """<div id="result"><div id="ssr-snapshot">
<table><tr><td>IP 地址</td><td>1.1.1.1</td></tr><tr><td>信任评分</td><td>72 / 100</td></tr></table>
<h3>场景评估</h3><p>example</p><p>footer</p></div></div>
<script type="application/ld+json">{"@type":"Thing","identifier":"1.1.1.1",
"additionalProperty":[{"name":"信任评分","value":"68/100"}]}</script>"""


class Reports(unittest.TestCase):
    def test_target(self):
        self.assertEqual(ip_report.address("https://ip.net.coffee/ip/1.1.1.1?x=1"), TARGET)
        self.assertEqual(ip_report.address("https://ip.net.coffee/ip/2606%3A4700%3A%3A1111"),
                         ipaddress.ip_address("2606:4700::1111"))
        for value in ("https://ip.net.coffee@elsewhere.test/ip/1.1.1.1",
                      "https://ip.net.coffee/ip/1.1.1.1/next", "1.1.1.1/24", "fe80::1%en0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ip_report.address(value)

    def test_sources_must_match(self):
        with self.assertRaises(ValueError):
            ip_report.read_page(SNAPSHOT, ipaddress.ip_address("8.8.8.8"))
        with self.assertRaises(ValueError):
            ip_report.lookup('{"ip":"8.8.8.8","asn":1}', TARGET)
        with self.assertRaises(ValueError):
            ip_report.lookup('{"ip":"1.1.1.1"}', TARGET)

    def test_conflict_and_sharing(self):
        data = ip_report.read_page(SNAPSHOT, TARGET)
        self.assertEqual(data["cached_snapshot"]["sections"], {"场景评估": "example"})
        sources = {"page": {"data": data, "status": "available"},
                   "lookup": {"data": {"reputation": {"trust_score": 68, "is_vpn": False},
                                       "network": {"ip": str(TARGET), "asn": "private identifier"}},
                              "status": "available"}}
        scores = ip_report.scores(sources)
        self.assertTrue(scores["disagreement"])
        self.assertEqual(scores["reported_out_of_100"]["cached_table"], 72)
        shared = ip_report.share_summary({"ip": str(TARGET), "sources": sources, "provider_trust_scores": scores})
        self.assertNotIn(str(TARGET), json.dumps(shared))
        self.assertNotIn("private identifier", json.dumps(shared))
        self.assertIs(shared["provider_flags"]["is_vpn"], False)

    def test_saved_dynamic_cards(self):
        html = """<div id="result"><div class="ip-head"><a class="ip">1.1.1.1</a></div>
        <div class="result-body"><div class="card"><h3>Technical</h3><div>Ports: cached observation</div>
        <button>Refresh now</button><script>untrusted()</script></div></div></div>"""
        cards = ip_report.read_page(html, TARGET)["rendered_cards"]
        self.assertEqual(cards, [{"heading": "Technical", "content": "Technical Ports: cached observation"}])

    def test_partial_sources(self):
        def source(url):
            if "/dnsbl/" in url:
                return {"results": [{"listed": False, "status": "nxdomain"},
                                    {"listed": False, "status": "rcode2"}]}
            if "/radar/" in url:
                return {"human": 0}
            raise ValueError("HTTP 429")
        sections = collect_details(TARGET, "AS13335", source)
        self.assertEqual(sections["dnsbl"]["status"], "partial")
        counts = sections["dnsbl"]["data"]["counts"]
        self.assertEqual((counts["not_listed"], counts["unknown"]), (1, 1))
        self.assertEqual(sections["radar"]["data"]["human_percent"], 0)
        self.assertEqual(sections["heat"]["status"], "unavailable")
        self.assertEqual(sections["ports"]["status"], "import_only")

    def test_local_without_network(self):
        for value in ("10.0.0.1", "127.0.0.1", "224.0.0.1", "::1", "fe80::10"):
            with patch.object(sys, "argv", ["ip_report.py", value]), patch.object(ip_report, "fetch") as fetch:
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(ip_report.main(), 0)
                fetch.assert_not_called()
                self.assertEqual(json.loads(out.getvalue())["status"], "not_applicable")

    def test_current_vantage(self):
        def source(url):
            if url.endswith("/trace"):
                return "ip=1.1.1.1\n"
            if "/api/ip/lookup/" in url:
                return '{"ip":"1.1.1.1","asn":13335}'
            if url.startswith(ip_report.RIPE):
                raise ValueError("HTTP 503")
            return SNAPSHOT
        with patch.object(sys, "argv", ["ip_report.py", "--current"]), patch.object(ip_report, "fetch", source):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(ip_report.main(), 0)
            result = json.loads(out.getvalue())
            self.assertEqual(result["vantage"]["client"], "current curl process")
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["sources"]["ripe_route"]["reason"], "HTTP 503")

    def test_local_socket_readers(self):
        for system, text, expected in (
            ("Darwin", "p99\nn127.0.0.1:1234\nn*:2345\n", [(1234, "loopback"), (2345, "wildcard")]),
            ("Linux", "LISTEN 0 64 [::1]:3456 [::]:*\n", [(3456, "loopback")]),
            ("Windows", "  TCP    192.0.2.1:4567  0.0.0.0:0  LISTENING\n", [(4567, "specific_interface")]),
        ):
            proc = SimpleNamespace(returncode=0, stdout=text, stderr="")
            with patch("shutil.which", return_value="/bin/ss"), patch("subprocess.run", return_value=proc):
                _, rows = local_listeners.sockets(system)
            self.assertEqual([(row["port"], row["binding"]) for row in rows], expected)


if __name__ == "__main__":
    unittest.main()
