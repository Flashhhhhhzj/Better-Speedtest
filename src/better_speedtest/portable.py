"""Linux and Windows network diagnostics and HTTP speed tests."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import shutil
import socket
from statistics import median
import subprocess
import sys
import threading
import time

import psutil
import requests

HOST = "speed.cloudflare.com"
DOWNLOAD = f"https://{HOST}/__down"
UPLOAD = f"https://{HOST}/__up"


def command(*args):
    if not shutil.which(args[0]):
        return ""
    try:
        proc = subprocess.run(args, capture_output=True, timeout=5)
        return proc.stdout.decode("utf-8", errors="replace").strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def route():
    if sys.platform == "win32":
        script = """
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        $r = Find-NetRoute -RemoteIPAddress 1.1.1.1 | Where-Object NextHop | Select-Object -First 1
        if ($r) {
          $dns = (Get-DnsClientServerAddress -InterfaceIndex $r.InterfaceIndex).ServerAddresses
          @{dev=$r.InterfaceAlias;gateway=$r.NextHop;dns=($dns -join '  ')} | ConvertTo-Json -Compress
        }
        """
        raw = command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script)
        return json.loads(raw or "{}")
    raw = command("ip", "-j", "route", "get", "1.1.1.1")
    result = json.loads(raw or "[{}]")[0]
    try:
        with open("/etc/resolv.conf", encoding="utf-8") as file:
            result["dns"] = "  ".join(re.findall(r"^nameserver\s+(\S+)", file.read(), re.M))
    except OSError:
        pass
    return result


def connection(ui):
    details = route()
    adapters = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    device = details.get("dev")
    if device not in adapters:
        # UDP connect selects a local address without transmitting a packet.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 443))
            local = sock.getsockname()[0]
        device = next((name for name, addresses in adapters.items()
                       if any(addr.address == local for addr in addresses)), "Unknown")
    ui.title("公网出口", "Public IP")
    ui.public_info(None)
    ui.title("本机网络", device)
    link = stats.get(device)
    if link:
        rate = f"{link.speed} Mbps" if link.speed > 0 else "N/A"
        ui.row("链路", f"{rate}  MTU {link.mtu}")
    for addr in adapters.get(device, []):
        if addr.family == socket.AF_INET:
            ui.row("IPv4", f"{addr.address}  Mask {addr.netmask or 'N/A'}")
        elif addr.family == socket.AF_INET6:
            ui.row("IPv6", addr.address)
        elif addr.family == psutil.AF_LINK:
            ui.row("MAC", addr.address)
    ui.pair(("网关", details.get("gateway") or "N/A"), ("DNS", details.get("dns") or "N/A"))
    proxy = requests.utils.get_environ_proxies(DOWNLOAD)
    ui.row("代理", "Enabled" if proxy.get("https") or proxy.get("all") else "Disabled")
    active = [name for name, state in stats.items() if state.isup and name != device and name != "lo"]
    if active:
        ui.row("其他", "  ".join(active))
    tunnels = [name for name in [device, *active] if re.search(r"^(tun|tap|wg|ppp|tailscale|wireguard|wintun|zerotier|openvpn|vpn)", name, re.I)]
    if tunnels:
        ui.title("VPN", "Tunnel detected")
        ui.row("接口", "  ".join(tunnels))
    if sys.platform == "win32":
        wifi = command("netsh", "wlan", "show", "interfaces")
        ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", wifi, re.M)
        if ssid:
            ui.title("无线网络", "Wi-Fi")
            ui.row("名称", "SSID " + ssid[1].strip())
    else:
        for name in [device, *active]:
            if os.path.isdir(f"/sys/class/net/{name}/wireless"):
                ui.title("无线网络", name)
                ssid = command("iwgetid", name, "--raw")
                if ssid:
                    ui.row("名称", "SSID " + ssid)
    return device


def counters(device):
    adapter = psutil.net_io_counters(pernic=True, nowrap=False).get(device)
    if adapter is None:
        raise ValueError(f"无法读取网卡 {device} 的流量计数。")
    return time.monotonic(), adapter.bytes_recv, adapter.bytes_sent


class Transfers:
    def __init__(self):
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.totals = [0, 0]
        self.errors = []
        self.retries = 0

    def record(self, direction, size):
        with self.lock:
            if not self.stop.is_set():
                self.totals[direction] += size

    def worker(self, direction):
        size = 256 * 1024
        failures = 0
        while not self.stop.is_set():
            try:
                with requests.Session() as session:
                    while not self.stop.is_set():
                        start = time.monotonic()
                        if direction == 0:
                            with session.get(DOWNLOAD, params={"bytes": size}, stream=True,
                                             timeout=(3, 3), allow_redirects=False) as response:
                                if response.status_code != 200:
                                    raise ValueError(f"HTTP {response.status_code}")
                                received = 0
                                for chunk in response.iter_content(65536):
                                    if self.stop.is_set():
                                        return
                                    received += len(chunk)
                                    self.record(0, len(chunk))
                                if received != size:
                                    raise ValueError("Incomplete download")
                        else:
                            with session.post(UPLOAD, data=os.urandom(size), timeout=(3, 3),
                                              allow_redirects=False) as response:
                                if response.status_code != 200:
                                    raise ValueError(f"HTTP {response.status_code}")
                                self.record(1, size)
                        failures = 0
                        if time.monotonic() - start < 0.5:
                            size = min(size * 2, 4 * 1024 * 1024)
            except (requests.RequestException, ValueError) as error:
                if self.stop.is_set():
                    return
                failures += 1
                if failures > 3:
                    with self.lock:
                        self.errors.append(str(error))
                    return
                if self.stop.wait(0.2 * failures):
                    return
                with self.lock:
                    self.retries += 1
                size = 256 * 1024


def probe_latency(session):
    start = time.monotonic()
    try:
        with session.get(DOWNLOAD, params={"bytes": 1}, timeout=(0.7, 0.7)) as response:
            if response.status_code == 200:
                return (time.monotonic() - start) * 1000
    except requests.RequestException:
        pass
    return None


def measure(ui, count, device):
    ui.title("实时流量", f"{device}  1 s interval  HTTP RTT")
    transfer = Transfers()
    delays = []
    initial = previous = counters(device)
    with ThreadPoolExecutor(max_workers=5) as pool, requests.Session() as probe:
        jobs = [pool.submit(transfer.worker, direction) for direction in (0, 0, 1, 1)]
        pending = None
        preview = False
        try:
            for index in range(1, count + 1):
                if pending is None:
                    pending = pool.submit(probe_latency, probe)
                time.sleep(max(0, previous[0] + 1 - time.monotonic()))
                current = counters(device)
                elapsed = current[0] - previous[0]
                rates = [(current[i] - previous[i]) / elapsed / 1e6 for i in (1, 2)]
                if min(rates) < 0:
                    raise ValueError("网卡计数已重置，请重新测速。")
                latency = "—"
                if pending.done():
                    delay = pending.result()
                    pending = None
                    if delay is not None:
                        delays.append(delay)
                        latency = f"{delay:.1f}"
                preview = ui.live_sample(*rates, latency, index, count, preview)
                previous = current
                if all(job.done() for job in jobs):
                    break
        finally:
            transfer.stop.set()
        for job in jobs:
            job.result()
    if preview:
        print(f"\033[{ui.LIVE_ROWS}A\033[J", end="")
    duration = previous[0] - initial[0]
    ui.title("测速结果", f"Cloudflare  {duration:.1f} s")
    rates = [total / duration / 1e6 if total else None for total in transfer.totals]
    if not any(rates):
        raise ValueError("Cloudflare 未返回有效传输数据，请检查网络或代理。")
    if ui.BOX and ui.INNER >= 49:
        ui.speed_panel(*rates, final=True)
    else:
        for name, rate in zip(("下载", "上传"), rates):
            ui.row(name, f"{rate:.2f} MB/s  {rate*8:.2f} Mbps" if rate is not None else "N/A")
    down, up = [(previous[i] - initial[i]) / duration / 1e6 for i in (1, 2)]
    ui.row("网卡均速", f"↓ {down:.2f} MB/s   ↑ {up:.2f} MB/s   {index} samples")
    typical = f"{median(delays):.1f} ms" if delays else "N/A"
    ui.row("HTTP RTT", f"Median {typical}  Replies {len(delays)}/{index}")
    if transfer.retries:
        ui.row("重试", str(transfer.retries))
    ui.row("节点", HOST)
    if transfer.errors or None in rates:
        ui.row("状态", "Partial results")
