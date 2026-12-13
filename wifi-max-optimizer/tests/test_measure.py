import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "scripts" / "measure.py"
spec = importlib.util.spec_from_file_location("measure", path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class CollectionTests(unittest.TestCase):
    def test_radio_filters_identifiers_and_neighbor_labels(self):
        network = {"_name": "SecretHome", "spairport_network_channel": "44 (5GHz, 80MHz)",
                   "spairport_signal_noise": "-55 dBm / -90 dBm"}
        rows = [{"_name": "en0", "spairport_current_network_information": network,
                 "spairport_airport_other_local_wireless_networks": [network]}]
        output = json.dumps({"SPAirPortDataType": [{"spairport_airport_interfaces": rows}]})
        with patch.object(m, "command", return_value=("ok", output)):
            interface, result, _ = m.radio(["en0"])
        self.assertEqual(interface, "en0")
        self.assertEqual(result["snr_db"], 35)
        self.assertEqual(result["visible_other_same_band_by_primary_channel"], {44: 1})
        self.assertNotIn("SecretHome", json.dumps(result))

    def test_forty_sent_with_no_reply(self):
        stats = m.ping_stats("40 packets transmitted, 0 packets received, 100.0% packet loss", 40, "failed")
        self.assertEqual((stats["status"], stats["loss_pct"]), ("complete", 100))
        self.assertNotIn("p95_ms", stats)

    def test_partial_run_and_duplicate_replies(self):
        stats = m.ping_stats("icmp_seq=0 time=1.5 ms\nicmp_seq=0 time=1.5 ms\n"
                             "icmp_seq=1 time=5 ms\n2 packets transmitted, 2 packets received", 8, "ok")
        self.assertEqual((stats["status"], stats["received"], stats["p95_ms"]), ("incomplete", 2, 5))
        self.assertIsNone(m.ping_stats("", 8, "timeout")["sent"])

    def test_skip_when_cost_is_unknown_or_restricted(self):
        for cost in ("unverified", "costly_or_constrained"):
            with patch.object(m, "cost_status", return_value=cost), patch.object(m, "command") as cmd:
                self.assertEqual(m.load_test("en0")["status"], "skipped")
                cmd.assert_not_called()

    def test_missing_developer_tools_does_not_launch_swift_shim(self):
        with patch.object(m, "command", return_value=("failed", "")) as cmd:
            self.assertEqual(m.cost_status(), "unverified")
            cmd.assert_called_once_with(["/usr/bin/xcode-select", "-p"])

    def test_loopback_and_unknown_route_labels(self):
        self.assertEqual(m.route_type("lo0", "en0"), "loopback")
        self.assertEqual(m.route_type("an unrecognized display label", "en0"), "unknown")

    def test_timeout_retains_observed_replies(self):
        error = m.subprocess.TimeoutExpired("ping", 3, output=b"icmp_seq=1 time=4.0 ms")
        with patch.object(m.subprocess, "run", side_effect=error):
            report = m.ping("192.0.2.1", 8)
        self.assertEqual((report["status"], report["received"], report["max_ms"]), ("timeout", 1, 4.0))
        self.assertNotIn("loss_pct", report)

    def test_missing_gateway_never_pings_tunnel_gateway_as_lan(self):
        with patch.object(m, "command", return_value=("ok", "192.0.2.1")), \
             patch.object(m, "route", return_value=("utun8", "192.0.2.1")):
            self.assertIsNone(m.gateway("en0"))

    def test_unassociated_stops_active_probes(self):
        with patch.object(m.platform, "system", return_value="Darwin"), \
             patch.object(m, "wifi_interfaces", return_value=["en0"]), \
             patch.object(m, "radio", return_value=(None, {"status": "not_associated"}, None)), \
             patch.object(m, "route", return_value=("en1", None)), patch.object(m, "ping") as ping, \
             patch.object(m, "load_test") as load, patch.object(m, "https_checks") as https:
            self.assertEqual(m.snapshot(8, True, False)["status"], "wifi_unverified")
            ping.assert_not_called()
            load.assert_not_called()
            https.assert_not_called()

    def test_partial_load_with_positive_samples_only(self):
        with patch.object(m, "cost_status", return_value="no_system_cost_flag"), \
             patch.object(m, "command", return_value=("failed", '{"dl_throughput":17000000,"error_code":-1,"ul_throughput":0}')):
            out = m.load_test("en0")
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["download_mbps"], 17)
        self.assertNotIn("upload_mbps", out)


if __name__ == "__main__":
    unittest.main()
