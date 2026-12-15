"""Discover CCTV cameras on the local network.

Purely stdlib (socket / ipaddress / concurrent.futures) so it works in the
frozen exe without extra dependencies. The scan probes the machine's own
subnet(s) for hosts that have common camera ports open (RTSP 554, HTTP 80,
Dahua 37777, Hikvision 8000, etc.) and produces candidate RTSP URLs. The UI
then lets the shopkeeper pick which discovered devices to add.

This module never opens a video stream by itself - it only probes ports and
builds candidate URLs (verifying a stream needs credentials we do not have).
"""

import concurrent.futures
import ipaddress
import logging
import socket
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Ports typically used by IP cameras / DVRs / NVRs.
COMMON_PORTS = (554, 80, 8000, 8080, 37777, 9000)

# Common RTSP path templates (Hikvision, Dahua, generic RTSP servers).
_RTSP_PATHS = (
    "",
    "/stream1",
    "/stream2",
    "/live",
    "/h264",
    "/videoMain",
    "/cam/realmonitor?channel=1&subtype=0",
    "/ch01_00000000000000000000000000.mjpeg",
)


@dataclass
class DiscoveredCamera:
    """A host found with camera-related ports open."""

    ip: str
    ports: List[int] = field(default_factory=list)
    rtsp_url: str = ""
    candidates: List[str] = field(default_factory=list)


def local_ipv4s() -> List[str]:
    """IPv4 addresses assigned to this machine (private ones first)."""
    found: set = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            found.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    ordered = sorted(
        found,
        key=lambda ip: (not _is_private(ip), ip),
    )
    return ordered


def _is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


def subnets(local_ips: List[str], prefix: int = 24) -> List[str]:
    """The /24 networks this machine belongs to (deduplicated)."""
    networks: List[str] = []
    seen: set = set()
    for ip in local_ips:
        try:
            network = str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))
        except ValueError:
            continue
        if network not in seen:
            seen.add(network)
            networks.append(network)
    return networks


def hosts_in_network(network: str) -> List[str]:
    return [str(host) for host in ipaddress.ip_network(network, strict=False).hosts()]


def rtsp_candidates(host: str, port: int = 554) -> List[str]:
    """Candidate RTSP URLs for a host (user/password to be filled in later)."""
    base = f"rtsp://{host}:{port}"
    return [base + path for path in _RTSP_PATHS]


def _port_open(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_host(host: str, ports: Tuple[int, ...], timeout: float) -> Optional[DiscoveredCamera]:
    open_ports = sorted(port for port in ports if _port_open(host, port, timeout))
    if not open_ports:
        return None
    rtsp_port = 554 if 554 in open_ports else open_ports[0]
    candidates = rtsp_candidates(host, rtsp_port)
    return DiscoveredCamera(ip=host, ports=open_ports, rtsp_url=candidates[0], candidates=candidates)


def scan_network(
    timeout: float = 0.3,
    max_workers: int = 80,
    ports: Tuple[int, ...] = COMMON_PORTS,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> List[DiscoveredCamera]:
    """Probe every host on the local subnet(s) for camera ports.

    Returns discovered cameras sorted by IP. `progress_cb(done, total)` is
    called periodically so a UI thread can show progress.
    """
    addresses: List[str] = []
    for network in subnets(local_ipv4s()):
        addresses.extend(hosts_in_network(network))
    addresses = sorted(set(addresses), key=lambda ip: ipaddress.ip_address(ip))

    results: List[DiscoveredCamera] = []
    total = len(addresses)
    if total == 0:
        return results

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(scan_host, address, ports, timeout): address
            for address in addresses
        }
        done = 0
        for future in concurrent.futures.as_completed(futures):
            done += 1
            try:
                result = future.result()
            except Exception:
                continue
            if result is not None:
                results.append(result)
            if progress_cb is not None and (done % 32 == 0 or done == total):
                try:
                    progress_cb(done, total)
                except Exception:
                    logger.exception("scan progress callback failed")

    results.sort(key=lambda item: ipaddress.ip_address(item.ip))
    return results
