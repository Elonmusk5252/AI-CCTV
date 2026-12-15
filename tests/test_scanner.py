import unittest
from unittest import mock

from app.camera import scanner


class ScannerUnitTests(unittest.TestCase):
    def test_rtsp_candidates(self):
        candidates = scanner.rtsp_candidates("192.168.1.50")
        self.assertTrue(candidates)
        self.assertTrue(candidates[0].startswith("rtsp://192.168.1.50:554"))
        self.assertIn("rtsp://192.168.1.50:554/stream1", candidates)
        self.assertTrue(all(c.startswith("rtsp://192.168.1.50:554") for c in candidates))

    def test_subnets_and_hosts(self):
        nets = scanner.subnets(["192.168.1.5"])
        self.assertEqual(nets, ["192.168.1.0/24"])
        hosts = scanner.hosts_in_network("192.168.1.0/24")
        self.assertEqual(len(hosts), 254)
        self.assertIn("192.168.1.50", hosts)

    def test_scan_host_closed_ports_returns_none(self):
        with mock.patch.object(scanner, "_port_open", return_value=False):
            result = scanner.scan_host("192.168.1.20", (554, 80), 0.1)
        self.assertIsNone(result)

    def test_scan_host_open_ports(self):
        with mock.patch.object(
            scanner,
            "_port_open",
            side_effect=lambda host, port, timeout: port in (554, 80),
        ):
            result = scanner.scan_host("192.168.1.20", (554, 80), 0.1)
        self.assertIsNotNone(result)
        self.assertEqual(result.ports, [80, 554])
        self.assertTrue(result.rtsp_url.startswith("rtsp://192.168.1.20:554"))

    def test_scan_network_returns_empty_without_open_ports(self):
        with mock.patch.object(
            scanner,
            "local_ipv4s",
            return_value=["192.168.1.5"],
        ):
            with mock.patch.object(scanner, "_port_open", return_value=False):
                results = scanner.scan_network(timeout=0.01)
        self.assertEqual(results, [])

    def test_scan_network_collects_found_cameras(self):
        with mock.patch.object(
            scanner,
            "local_ipv4s",
            return_value=["192.168.1.5"],
        ):
            with mock.patch.object(
                scanner,
                "_port_open",
                side_effect=lambda host, port, timeout: host == "192.168.1.64" and port == 554,
            ):
                results = scanner.scan_network(timeout=0.01)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].ip, "192.168.1.64")
        self.assertEqual(results[0].ports, [554])

    def test_scan_network_sorts_by_ip(self):
        with mock.patch.object(
            scanner,
            "local_ipv4s",
            return_value=["192.168.1.5"],
        ):
            def open_port(host, port, timeout):
                return host in ("192.168.1.10", "192.168.1.2")

            with mock.patch.object(scanner, "_port_open", side_effect=open_port):
                results = scanner.scan_network(timeout=0.01)
        self.assertEqual([r.ip for r in results], ["192.168.1.2", "192.168.1.10"])


if __name__ == "__main__":
    unittest.main()
