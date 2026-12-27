#!/usr/bin/env python3
"""Better Speedtest CLI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import os
import shutil
import re
import subprocess
import sys
import time
import unicodedata


def read(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=4).stdout.strip()


def field(text, key):
    match = re.search(r"^[ \t]*" + re.escape(key) + r"[ \t]*:[ \t]*(.+)$", text, re.M)
    return match.group(1).strip() if match else "—"


TTY = sys.stdout.isatty() and os.getenv("TERM") != "dumb"
COLOR = TTY and "NO_COLOR" not in os.environ
WIDTH = min(96, shutil.get_terminal_size().columns - 1)
BOX = TTY and WIDTH >= 40
INNER = WIDTH - 6
# SGR 39 uses the terminal profile's default foreground on any background.
FOREGROUND = "39"
MUTED = "38;5;244"
ANSI = re.compile(r"\033\[[0-9;]*m")


def paint(value, code):
    return f"\033[{code}m{value}\033[0m" if COLOR and code != FOREGROUND else str(value)


def cells(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in ANSI.sub("", text) if not unicodedata.combining(c))


def center(text, width):
    space = max(0, width - cells(text))
    return " " * (space // 2) + text + " " * (space - space // 2)


def line(text=""):
    if not BOX:
        print("  " + text)
        return
    border = paint("│", MUTED)
    if cells(text) > INNER:
        # Wrap long addresses and provider names at terminal cell boundaries.
        text = ANSI.sub("", text)
        while cells(text) > INNER:
            split = INNER
            while cells(text[:split]) > INNER:
                split -= 1
            line(text[:split])
            text = text[split:]
    print(border + "  " + text + " " * (INNER - cells(text) + 2) + border)


def title(label, detail=""):
    if not BOX:
        print(f"\n━━ {label}:{detail}")
        return
    section = " " + label + " "
    gap = WIDTH - 6 - cells(section) - cells(detail)
    if gap < 3:
        title(label)
        line(paint(detail, MUTED))
        return
    print(paint("├─", MUTED) + section + paint("─" * gap + " " + detail + " ─┤", MUTED))


def row(label, value):
    line(paint(label + ":", MUTED) + str(value))


def pair(left, right):
    a, b = (paint(k + ":", MUTED) + str(v) for k, v in (left, right))
    if BOX and cells(a) + cells(b) + 3 <= INNER:
        right_start = min(INNER // 2 + 1, INNER - cells(b))
        line(a + " " * max(3, right_start - cells(a)) + b)
    else:
        line(a)
        line(b)


LOGO = {
    "S": (".#####", "##....", ".####.", "....##", "....##", "#####."),
    "P": ("#####.", "##..##", "##..##", "#####.", "##....", "##...."),
    "E": ("######", "##....", "#####.", "##....", "##....", "######"),
    "D": ("#####.", "##..##", "##..##", "##..##", "##..##", "#####."),
    "T": ("######", "..##..", "..##..", "..##..", "..##..", "..##.."),
}
DIGITS = {  # 5x7 rounded font: equal upper/lower counters, diagonal 2/4/7
    "0": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "..##.", ".#...", "#....", "#####"),
    "3": (".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "#....", "####.", "....#", "#...#", ".###."),
    "6": (".###.", "#...#", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", "..#..", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "#...#", ".###."),
    ".": (".", ".", ".", ".", ".", ".", "#"),
}
UNIT_MBS = (  # 5-row-tall half-block "MB/s", smaller than the 7-row digits
    "#...#.###...#...",
    "##.##.#..#..#.##",
    "#.#.#.###..#.#..",
    "#...#.#..#.#..#.",
    "#...#.###.#..##.",
)
HALF = {(False, False): " ", (True, False): "▀", (False, True): "▄", (True, True): "█"}


def pack_half(plain, codes):
    """Pack a pixel bitmap into terminal rows of half-block characters."""
    if len(plain) % 2:
        plain = plain + ["." * len(plain[0])]
    rows = [plain[k:k + 2] for k in range(0, len(plain), 2)]
    if isinstance(codes, str):
        codes = [codes] * len(rows)
    return [paint("".join(HALF[a == "#", b == "#"] for a, b in zip(top, bottom)), code)
            for (top, bottom), code in zip(rows, codes)]


def block_art(glyphs, width, codes, suffix=None, suffix_code=None, gap=1):
    """8-bit pixel font; optional smaller pixel suffix aligned to the bottom baseline."""
    plain = [".".join(parts) for parts in zip(*glyphs)]
    num_w = len(plain[0])
    suf_w = len(suffix[0]) + gap if suffix else 0
    if num_w + suf_w > width:
        return None
    if not suffix:
        return pack_half(plain, codes)
    # Pad the shorter suffix at the top so both sit on the same bottom baseline.
    pad = len(plain) - len(suffix)
    suf_rows = ["." * len(suffix[0])] * pad + list(suffix)
    if len(plain) % 2:
        plain = plain + ["." * num_w]
        suf_rows = suf_rows + ["." * len(suffix[0])]
    out = []
    for k in range(0, len(plain), 2):
        left = "".join(HALF[a == "#", b == "#"] for a, b in zip(plain[k], plain[k + 1]))
        right = "".join(HALF[a == "#", b == "#"] for a, b in zip(suf_rows[k], suf_rows[k + 1]))
        out.append(paint(left, codes) + " " * gap + paint(right, suffix_code or codes))
    return out


DIGIT_HEIGHT = (len(DIGITS["0"]) + 1) // 2
LIVE_ROWS = DIGIT_HEIGHT + 2  # Section heading and speed labels


def banner():
    if not BOX:
        return
    print(paint("╭" + "─" * (WIDTH - 2) + "╮", MUTED))
    art = block_art([LOGO[c] for c in "SPEEDTEST"], INNER, FOREGROUND)
    if art:
        for part in art:
            line(center(part, INNER))
    else:
        line(paint(center("S P E E D T E S T", INNER), FOREGROUND))


def speed_panel(down, up, final=False):
    columns = []
    half = (INNER - 3) // 2
    unit = " MB/s"
    for label, speed in (("↓ 下载", down), ("↑ 上传", up)):
        number = f"{speed:.2f}" if speed is not None else "N/A"
        art = None
        if speed is not None:
            for digits in (2, 1):  # Prefer smaller matching pixel MB/s
                art = block_art([DIGITS[c] for c in f"{speed:.{digits}f}"], half, FOREGROUND,
                                suffix=UNIT_MBS, suffix_code=MUTED)
                if art:
                    break
            if art is None:
                for digits in (2, 1, 0):  # Narrow terminal: plain MB/s keeps decimals
                    art = block_art([DIGITS[c] for c in f"{speed:.{digits}f}"], half - len(unit), FOREGROUND)
                    if art:
                        art = [row + (paint(unit, MUTED) if i == DIGIT_HEIGHT - 2 else " " * len(unit))
                               for i, row in enumerate(art)]
                        break
        if speed is None or art is None:
            art = [""] * DIGIT_HEIGHT
            fallback = f"{number}{unit}" if speed is not None else number
            art[DIGIT_HEIGHT // 2] = paint(fallback, FOREGROUND)
        column = [paint(center(label, half), FOREGROUND)]
        column.extend(center(part, half) for part in art)
        if final:
            equivalent = f"{speed*8:.2f} Mbps" if speed is not None else ""
            column.append(paint(center(equivalent, half), MUTED))
        columns.append(column)
    for left, right in zip(*columns):
        line(left + "   " + right)


def sample(down, up, latency):
    timestamp = paint(time.strftime("%H:%M:%S"), MUTED)
    download = paint("↓ 下载:", MUTED) + f"{down:.2f}" + paint(" MB/s", MUTED)
    upload = paint("↑ 上传:", MUTED) + f"{up:.2f}" + paint(" MB/s", MUTED)
    ping = paint("延迟:", MUTED) + latency + paint(" ms", MUTED)
    fields = [timestamp, download, upload, ping]
    if not BOX:
        line("  ".join(fields))
        return
    if INNER >= 64:
        gap = (INNER - 59) // 3
        stops = (8 + gap, 27 + 2 * gap, 46 + 3 * gap)
        text = timestamp
        for stop, field in zip(stops, fields[1:]):
            text += " " * max(1, stop - cells(text)) + field
        if cells(text) <= INNER:
            line(text)
            return
    unit = " MB/s" if INNER >= 44 else ""
    line(" ".join([timestamp, paint(f"↓{down:.2f}{unit}", FOREGROUND),
                   paint(f"↑{up:.2f}{unit}", FOREGROUND), paint(f"{latency}ms", FOREGROUND)]))


def live_sample(down, up, latency, index, count, preview):
    if preview:
        print(f"\033[{LIVE_ROWS}A", end="")
    sample(down, up, latency)
    size = shutil.get_terminal_size()
    live = BOX and INNER >= 49 and size.lines >= LIVE_ROWS + 3 and size.columns > WIDTH
    if live:
        progress = round(10 * index / count)
        track = "━" * progress + "┄" * (10 - progress)
        title("实时网速", f"LIVE  {track}  {index}/{count}")
        speed_panel(down, up)
    sys.stdout.flush()
    return live


def system_proxy():
    settings = read("scutil", "--proxy")
    enabled = re.findall(r"(\w+)Enable : 1", settings)
    proxy = None
    for kind in ("HTTPS", "SOCKS"):
        if kind in enabled:
            host = field(settings, kind + "Proxy")
            port_number = field(settings, kind + "Port")
            if host != "—" and port_number.isdigit():
                scheme = "http" if kind == "HTTPS" else "socks5h"
                proxy = f"{scheme}://{host}:{port_number}"
                break
    if proxy is None and any(kind in enabled for kind in ("HTTPS", "SOCKS")):
        raise ValueError("系统代理已启用，但缺少有效的代理地址或端口。")
    return enabled, proxy


IPPURE_URL = "https://my.ippure.com/v1/info"


def public_info(proxy):
    pure = _fetch_json(IPPURE_URL, proxy, 4)
    if pure.get("ip"):
        row("公网", paint(pure["ip"], FOREGROUND) + (f"  AS{pure['asn']}" if pure.get("asn") else ""))
        row("运营", pure.get("asOrganization") or "Unknown")
        row("归属", " / ".join(filter(None, (pure.get("country"), pure.get("region"), pure.get("city")))) or "Unknown")
        return
    data = _fetch_json("https://ipwho.is/", proxy, 4)
    if not data:
        row("公网", "Unavailable")
        return
    address = data["ip"]

    def clean(value):
        return "".join(c for c in str(value or "") if c.isprintable()).strip()

    provider = data.get("connection") or {}
    isp = clean(provider.get("isp") or provider.get("org")) or "Unknown"
    asn = clean(provider.get("asn"))
    location = [clean(data.get(k)) for k in ("country", "region", "city")]
    row("公网", paint(address, FOREGROUND) + ("  AS" + asn if asn.isdigit() else ""))
    row("运营", isp)
    row("归属", " / ".join(dict.fromkeys(filter(None, location))) or "Unknown")


def vpn_details(device):
    services = read("scutil", "--nc", "list")
    connected = re.findall(r'\(Connected\)\s+\S+\s+(.+?)\s+"([^"]+)"', services)
    tunnels = {}
    for family in ("inet", "inet6"):
        for line in read("netstat", "-rn", "-f", family).splitlines():
            fields = line.split()
            if len(fields) < 4 or not re.fullmatch(r"(?:utun|ppp|ipsec)\d+", fields[3]):
                continue
            destination, _, flags, interface = fields[:4]
            if "U" not in flags or "I" in flags or destination.startswith(("fe80:", "ff", "169.254")):
                continue
            tunnels.setdefault(interface, set()).add(destination)
    if re.fullmatch(r"(?:utun|ppp|ipsec)\d+", device):
        tunnels.setdefault(device, set())
    if not connected and not tunnels:
        return False
    title("VPN", "Connected" if connected else "Tunnel detected")
    for protocol, name in connected:
        row("服务", f"{name}  {protocol}")
    for interface, routes in tunnels.items():
        link = read("ifconfig", interface)
        mtu = re.search(r"mtu (\d+)", link)
        row("接口", f"{interface}  MTU {mtu[1] if mtu else 'N/A'}")
        for family, address in re.findall(r"\b(inet6?) (\S+)", link):
            if not address.startswith("fe80:"):
                row("IPv6" if family == "inet6" else "IPv4", address)
        scope = "Default" if "default" in routes else "Routed"
        row("路由", f"{scope}  {len(routes)} routes")
    row("探测", f"1.1.1.1 via {device}")
    return True


def connection():
    route = read("route", "-n", "get", "1.1.1.1")
    device = field(route, "interface")
    if device == "—":
        raise ValueError("没有可用的 IPv4 出口，请检查网络连接。")
    ports = dict((dev, port) for port, dev in re.findall(
        r"Hardware Port: (.+)\nDevice: (\S+)", read("networksetup", "-listallhardwareports")))
    services = {dev: name for name, dev in re.findall(
        r"^\(\d+\) (.+)\n\(Hardware Port: .+, Device: (\S+)\)",
        read("networksetup", "-listnetworkserviceorder"), re.M)}
    port = ports.get(device, "Tunnel" if device.startswith("utun") else "Virtual / Unknown")
    service = services.get(device)
    info = read("networksetup", "-getinfo", service) if service else ""
    link = read("ifconfig", device)
    media = field(link, "media")
    mtu = re.search(r"mtu (\d+)", link)
    enabled, proxy = system_proxy()
    title("公网出口", "Public IP")
    public_info(proxy)
    title("本机网络", f"{device}  {port}  {field(link, 'status').capitalize()}")
    if service and service != port:
        row("服务", service)
    mac = field(info, "Ethernet Address")
    if mac == "—":
        mac = field(info, "Wi-Fi ID")
    media = media.replace("autoselect (", "").rstrip(")").replace("<full-duplex>", "Full Duplex")
    media = media.replace("1000baseT", "1000BASE-T").replace("100baseTX", "100BASE-TX")
    row("链路", f"{media}  MTU {mtu[1] if mtu else 'N/A'}  MAC {mac}")
    mode = info.splitlines()[0].removesuffix(" Configuration") if info else "—"
    for address, mask in re.findall(r"\binet (\S+) netmask (\S+)", link):
        subnet = str(ipaddress.IPv4Address(int(mask, 0)))
        row("IPv4", f"{address}  {mode}  Mask {subnet}")
    for address, prefix in re.findall(r"\binet6 (\S+) prefixlen (\d+)", link):
        row("IPv6", f"{address}/{prefix}")
    dns = read("scutil", "--dns").split("DNS configuration (for scoped queries)")[0]
    servers = re.findall(r"nameserver\[\d+\] : (\S+)", dns)
    pair(("网关", field(route, "gateway")), ("DNS", "  ".join(dict.fromkeys(servers)) or "—"))
    proxy_status = " / ".join(enabled) or "Disabled"
    adapters = read("scutil", "--nwi").partition("Network interfaces:")[2].split()
    others = [f"{ports.get(dev, dev)} ({dev})" for dev in adapters if dev != device]
    if others:
        pair(("代理", proxy_status), ("其他", "  ".join(others)))
    else:
        row("代理", proxy_status)
    vpn = vpn_details(device)
    return device, next((dev for dev in adapters if ports.get(dev) == "Wi-Fi"), None), bool(enabled) or vpn


def wifi_report(device):
    try:
        raw = subprocess.check_output(
            ["system_profiler", "-json", "SPAirPortDataType"],
            timeout=12, stderr=subprocess.DEVNULL)
        interfaces = json.loads(raw)["SPAirPortDataType"][0]["spairport_airport_interfaces"]
        card = next(item for item in interfaces if item["_name"] == device)
        return card, card["spairport_current_network_information"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, StopIteration):
        return None


def wifi_details(device, report):
    title("无线网络", device)
    if not report:
        row("状态", "Unavailable")
        return
    card, network = report

    def value(key):
        return str(network.get("spairport_" + key) or "N/A").strip()

    name = "".join(c for c in network.get("_name", "N/A") if c.isprintable())
    row("名称", f"SSID {name}  BSSID {value('network_bssid')}")
    address = read("ifconfig", device)
    ip = re.search(r"\binet (\S+)", address)
    mac = card.get("spairport_wireless_mac_address", "N/A")
    row("地址", f"IPv4 {ip[1] if ip else 'N/A'}  MAC {mac}")
    router = field(read("networksetup", "-getinfo", "Wi-Fi"), "Router")
    security = value("security_mode").removeprefix("spairport_security_mode_")
    security = security.replace("_", " ").replace("personal", "Personal").replace("enterprise", "Enterprise")
    security = re.sub(r"\bwpa", "WPA", security)
    kind = value("network_type").removeprefix("spairport_network_type_")
    mode = "Infrastructure" if kind == "station" else kind
    pair(("网关", router), ("安全", f"{security}  {mode}"))
    channel = re.sub(r"(\d)([MG]Hz)", r"\1 \2", value("network_channel"))
    row("信道", f"{channel}  {value('network_country_code')}  PHY {value('network_phymode')}")
    signal = re.findall(r"(-?\d+) dBm", value("signal_noise"))
    if len(signal) == 2:
        rssi, noise = map(int, signal)
        row("信号", f"RSSI {rssi} dBm  Noise {noise} dBm  SNR {rssi-noise} dB")
    rate = value("network_rate")
    if rate != "N/A":
        rate += " Mbps"
    row("速率", f"Tx {rate}  MCS {value('network_mcs')}  NSS {value('network_nss')}")


def counters(device):
    lines = read("netstat", "-ibn", "-I", device).splitlines()
    for line in lines[1:]:
        if "<Link#" in line:
            # Tunnel interfaces have an empty hardware address column.
            values = dict(zip(reversed(lines[0].split()), reversed(line.split())))
            return time.monotonic(), int(values["Ibytes"]), int(values["Obytes"])
    raise ValueError(f"无法读取 {device} 的流量计数。")


def measure(device, count, system_route):
    start = time.monotonic()
    title("实时流量", f"{device}  1 s interval  ICMP 1.1.1.1" if INNER >= 48 else f"{device}  MB/s")
    delays = []
    preview = False
    initial = previous = counters(device)
    args = ["networkQuality", "-c", "-M", str(count + 1)]
    if not system_route:
        args.extend(["-I", device])
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as test:
        try:
            for index in range(1, count + 1):
                reply = read("ping", "-n", "-b", device, "-c", "1", "-W", "800", "-t", "1", "1.1.1.1")
                match = re.search(r"time=([\d.]+)", reply)
                latency = "—"
                if match:
                    delays.append(float(match[1]))
                    latency = f"{delays[-1]:.1f}"
                time.sleep(max(0, previous[0] + 1 - time.monotonic()))
                current = counters(device)
                elapsed = current[0] - previous[0]
                down, up = [(current[i] - previous[i]) / elapsed / 1e6 for i in (1, 2)]
                if min(down, up) < 0:
                    raise ValueError("网卡计数已重置，请重新测速。")
                preview = live_sample(down, up, latency, index, count, preview)
                previous = current
            output, error = test.communicate(timeout=10)
        finally:
            if test.poll() is None:
                test.kill()
    if preview:
        print(f"\033[{LIVE_ROWS}A\033[J", end="")
    title("测速结果", f"Apple networkQuality  {time.monotonic()-start:.1f} s")
    average = f"{sum(delays)/len(delays):.1f} ms" if delays else "—"

    if test.returncode or not output.strip():
        raise ValueError(error.strip() or "Apple 测速未返回结果。")
    result = json.loads(output)
    if "error_code" in result:
        raise ValueError(f"{result.get('error_domain', 'networkQuality')} {result['error_code']}")
    if not any(key in result for key in ("dl_throughput", "ul_throughput")):
        raise ValueError("networkQuality returned no throughput data")
    state = result.get("other", {}).get("proxy_state", {})
    path = "Proxied" if state.get("proxied") else "Direct" if state.get("not_proxied") else "Unknown"
    dl = result.get("dl_throughput")
    ul = result.get("ul_throughput")
    if BOX and INNER >= 49:
        speed_panel(dl / 8e6 if dl is not None else None, ul / 8e6 if ul is not None else None, final=True)
    else:
        for label, rate in (("下载", dl), ("上传", ul)):
            if rate is None:
                row(label, "N/A")
            else:
                row(label, paint(f"{rate/8e6:.2f} MB/s", FOREGROUND) + f"  {rate/1e6:.2f} Mbps")
    duration = previous[0] - initial[0]
    avg_down = (previous[1] - initial[1]) / duration / 1e6
    avg_up = (previous[2] - initial[2]) / duration / 1e6
    row("网卡均速", f"↓ {avg_down:.2f} MB/s   ↑ {avg_up:.2f} MB/s   {count} samples")
    pair(("路径", f"{path}  {result.get('interface_name', 'N/A')}"),
         ("Ping", f"Avg {average}  Replies {len(delays)}/{count}"))
    metrics = []
    if "base_rtt" in result:
        metrics.append(f"Idle {result['base_rtt']:.1f} ms")
    if "responsiveness" in result:
        metrics.append(f"Responsiveness {result['responsiveness']:.0f} RPM")
    if metrics:
        row("质量", "  ".join(metrics))
    row("节点", result.get("test_endpoint", "—"))


WORLD_POLYS = (
    # North America
    ((-168,66),(-166,60),(-162,55),(-152,58),(-140,60),(-130,54),(-124,48),(-124,40),(-117,32),
     (-110,23),(-105,20),(-92,15),(-83,9),(-78,8),(-82,12),(-87,21),(-97,26),(-90,29),(-82,25),
     (-81,31),(-75,36),(-70,42),(-66,45),(-60,46),(-65,50),(-55,52),(-64,60),(-78,63),(-88,69),
     (-110,70),(-130,70),(-150,71),(-165,69)),
    # Greenland
    ((-52,60),(-44,60),(-33,67),(-20,72),(-20,81),(-45,83),(-68,78),(-58,68)),
    # South America
    ((-78,9),(-72,12),(-62,10),(-52,4),(-35,-6),(-38,-14),(-42,-23),(-48,-26),(-53,-34),
     (-64,-42),(-67,-55),(-75,-50),(-73,-40),(-71,-30),(-71,-18),(-81,-5),(-78,2)),
    # Europe
    ((-9,37),(-9,43),(-2,44),(-4,48),(2,51),(8,54),(10,58),(5,61),(12,67),(22,70),(32,69),
     (40,66),(55,68),(60,60),(50,50),(40,46),(30,46),(28,41),(24,38),(20,40),(16,41),(14,45),
     (10,44),(5,43),(0,39),(-5,36)),
    # UK & Ireland
    ((-6,50),(1,51),(2,53),(-2,58),(-6,57),(-5,53)),
    # Africa
    ((-17,15),(-13,9),(-8,5),(2,6),(9,4),(12,-6),(12,-17),(16,-28),(20,-34),(28,-33),
     (35,-24),(40,-15),(41,-2),(50,11),(43,12),(38,20),(33,31),(24,32),(11,33),(10,37),
     (-5,35),(-10,30),(-16,20)),
    # Madagascar
    ((44,-25),(47,-25),(50,-15),(49,-12),(45,-16)),
    # Asia
    ((27,40),(35,42),(45,40),(50,48),(58,56),(60,68),(80,72),(105,76),(130,72),(160,69),
     (178,66),(165,58),(160,52),(145,58),(136,44),(129,35),(126,38),(121,40),(118,36),
     (122,31),(119,24),(110,20),(108,16),(109,12),(104,10),(101,13),(101,6),(104,1),
     (99,8),(96,17),(90,22),(81,16),(77,8),(72,20),(66,25),(56,26),(48,30),(45,25),
     (59,22),(52,15),(44,13),(39,21),(34,29),(36,36),(30,36)),
    # Japan
    ((130,31),(136,34),(141,38),(145,44),(141,44),(139,37),(133,34)),
    # Sri Lanka
    ((80,6),(82,7),(81,10),(80,9)),
    # Sumatra
    ((95,5),(98,3),(104,-2),(106,-6),(104,-6),(100,-1),(96,2)),
    # Java
    ((105,-6),(114,-8),(114,-9),(105,-7)),
    # Borneo
    ((109,1),(115,5),(119,4),(117,-3),(111,-3),(109,0)),
    # Sulawesi
    ((119,-5),(122,-4),(125,1),(120,0),(119,-2)),
    # Philippines
    ((120,14),(122,18),(124,14),(126,7),(122,7),(120,11)),
    # Australia
    ((114,-22),(122,-17),(131,-12),(136,-12),(141,-17),(143,-11),(148,-19),(153,-27),
     (150,-37),(141,-38),(132,-32),(115,-34),(113,-27)),
    # New Zealand
    ((167,-46),(171,-42),(175,-37),(178,-37),(175,-41),(170,-46)),
    # Papua New Guinea
    ((132,-2),(141,-3),(150,-10),(143,-9),(135,-5)),
)


def _point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _fetch_json(url, proxy, timeout=5):
    if sys.platform != "darwin":
        from urllib.error import HTTPError, URLError
        from urllib.request import Request, urlopen
        try:
            request = Request(url, headers={"User-Agent": "Better-Speedtest/0.2.2", "Accept": "application/json"})
            with urlopen(request, timeout=timeout) as response:
                return parse_response(url, response.read())
        except HTTPError as error:
            reason = f"HTTP {error.code}"
        except (OSError, URLError) as error:
            cause = getattr(error, "reason", error)
            reason = "Timeout" if isinstance(cause, TimeoutError) else "Connection error"
        except (ValueError, TypeError, KeyError):
            reason = "Invalid response"
        return {"error": reason} if url == IPPURE_URL else {}
    path = ["--proxy", proxy or "", "--noproxy", ""]
    if not proxy:
        path.append("-4")
    try:
        out = subprocess.run(
            ["curl", "-q", "-fsSL", *path, "--max-time", str(timeout), "-A", "curl/8.0", url],
            capture_output=True, text=True, timeout=timeout + 2,
        )
        if out.returncode == 0 and out.stdout.strip():
            return parse_response(url, out.stdout)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        pass
    return {}


def parse_response(url, raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("success") is False:
        return {}
    if not url.startswith("https://rdap.org/"):
        data["ip"] = str(ipaddress.ip_address(data["ip"]))
    return data


def _flag(cc):
    if not cc or len(cc) != 2 or not cc.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in cc.upper())


def _ippure_tier(score):
    if score <= 15:
        return "极度纯净", "38;5;42"
    if score <= 25:
        return "纯净", "38;5;77"
    if score <= 40:
        return "轻度风险", "38;5;154"
    if score <= 50:
        return "中度风险", "38;5;220"
    if score <= 70:
        return "高风险", "38;5;208"
    return "极高风险", "38;5;196"


def _risk_bar(score):
    bar_w = min(60, INNER - 6)
    score = max(0, min(100, int(round(score))))
    label, badge_color = _ippure_tier(score)
    badge = f" {score}% {label} "
    pos = min(bar_w - 1, round(score / 100 * (bar_w - 1)))
    badge_start = max(0, min(bar_w - cells(badge), pos - cells(badge) // 2))
    line(" " * badge_start + paint(badge, f"1;{badge_color}"))
    line(" " * pos + paint("▼", badge_color))
    colors = ((15, "38;5;42"), (25, "38;5;77"), (40, "38;5;154"),
              (50, "38;5;220"), (70, "38;5;208"), (100, "38;5;196"))
    bar = ""
    for i in range(bar_w):
        pct = (i + 0.5) / bar_w * 100
        code = next(c for limit, c in colors if pct <= limit)
        bar += paint("━", code)
    line(bar)
    ticks = [0, 15, 25, 40, 50, 70, 100]
    tick_line = [" "] * (bar_w + 4)
    for t in ticks:
        tx = min(bar_w - 1, round(t / 100 * (bar_w - 1)))
        ts = str(t)
        start = max(0, tx - len(ts) // 2)
        for j, ch in enumerate(ts):
            if start + j < len(tick_line):
                tick_line[start + j] = ch
    line(paint("".join(tick_line).rstrip(), MUTED))


MAJOR_CITIES = (
    ("New York", 40.71, -74.01, "R"),
    ("London", 51.51, -0.13, "L"),
    ("Dubai", 25.20, 55.27, "R"),
    ("Beijing", 39.90, 116.41, "L"),
    ("Tokyo", 35.68, 139.69, "R"),
    ("Sydney", -33.87, 151.21, "R"),
    ("Sao Paulo", -23.55, -46.63, "R"),
    ("Cape Town", -33.92, 18.42, "L"),
)


def _world_map(lat, lon, pin_label=""):
    cols = min(76, INNER - 2)
    rows = 15 if cols >= 64 else 12
    w, h = cols * 2, rows * 4
    lon0, lon1 = -170, 180
    lat0, lat1 = -56, 78
    bits = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
    grid = [[0] * w for _ in range(h)]
    for py in range(h):
        y = lat1 - (py + 0.5) / h * (lat1 - lat0)
        for px in range(w):
            x = lon0 + (px + 0.5) / w * (lon1 - lon0)
            for poly in WORLD_POLYS:
                if _point_in_poly(x, y, poly):
                    grid[py][px] = 1
                    break

    land_color = MUTED
    city_dot_color = MUTED
    city_text_color = MUTED
    pin_color = "1;38;5;196"
    pin_text_color = FOREGROUND

    # Build character + color cell grid so labels never break ANSI or borders.
    chars = []
    styles = []
    for r in range(rows):
        row_c, row_s = [], []
        for c in range(cols):
            val = 0
            for dy in range(4):
                for dx in range(2):
                    if grid[r * 4 + dy][c * 2 + dx]:
                        val |= bits[dy][dx]
            row_c.append(chr(0x2800 + val) if val else " ")
            row_s.append(land_color)
        chars.append(row_c)
        styles.append(row_s)

    occupied = set()

    def can_place(r, c, span):
        if r < 0 or r >= rows or c < 0 or c + span > cols:
            return False
        return all((r, x) not in occupied for x in range(c, c + span))

    def put_text(r, c, text, style):
        for i, ch in enumerate(text):
            chars[r][c + i] = ch
            styles[r][c + i] = style
            occupied.add((r, c + i))

    # Reserve and place the red location pin and its Country, City label first.
    if lat is not None and lon is not None:
        pin_col = max(0, min(cols - 2, int((lon - lon0) / (lon1 - lon0) * cols) - 1))
        pin_row = max(0, min(rows - 1, int((lat1 - lat) / (lat1 - lat0) * rows)))
        chars[pin_row][pin_col] = "📍"
        styles[pin_row][pin_col] = pin_color
        chars[pin_row][pin_col + 1] = ""  # Second terminal cell occupied by wide emoji
        styles[pin_row][pin_col + 1] = ""
        occupied.add((pin_row, pin_col))
        occupied.add((pin_row, pin_col + 1))

        if pin_label:
            clean = "".join(ch for ch in pin_label if ord(ch) < 128 or cells(ch) == 1).strip()
            if len(clean) > 26:
                clean = clean[:25] + "…"
            # Prefer right of pin; flip to left if near the right edge.
            if pin_col + 2 + len(clean) + 1 <= cols:
                put_text(pin_row, pin_col + 2, " " + clean, pin_text_color)
            elif pin_col - (len(clean) + 1) >= 0:
                put_text(pin_row, pin_col - len(clean) - 1, clean + " ", pin_text_color)

    # Add major world city markers and labels where they do not collide.
    for name, clat, clon, side in MAJOR_CITIES:
        if lat is not None and lon is not None and abs(clat - lat) < 8 and abs(clon - lon) < 10:
            continue
        cc = max(0, min(cols - 1, int((clon - lon0) / (lon1 - lon0) * cols)))
        cr = max(0, min(rows - 1, int((lat1 - clat) / (lat1 - lat0) * rows)))
        if (cr, cc) in occupied:
            continue
        chars[cr][cc] = "•"
        styles[cr][cc] = city_dot_color
        occupied.add((cr, cc))
        order = (cc + 1, cc - len(name)) if side == "R" else (cc - len(name), cc + 1)
        for start in order:
            if can_place(cr, start, len(name)):
                put_text(cr, start, name, city_text_color)
                break
        else:
            above = max(0, min(cols - len(name), cc - len(name) // 2))
            if can_place(cr - 1, above, len(name)):
                put_text(cr - 1, above, name, city_text_color)

    for r in range(rows):
        parts = []
        run, run_style = "", None
        for ch, st in zip(chars[r], styles[r]):
            if ch == "":
                continue
            if st != run_style:
                if run:
                    parts.append(paint(run, run_style))
                run, run_style = ch, st
            else:
                run += ch
        if run:
            parts.append(paint(run, run_style))
        line(center("".join(parts), INNER))


def ip_page():
    proxy = system_proxy()[1] if sys.platform == "darwin" else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        sources = (IPPURE_URL, "https://ipwho.is/", "https://ipinfo.io/json")
        requests = [pool.submit(_fetch_json, url, proxy, 6) for url in sources]
        pure, whois, info = (request.result() for request in requests)

    ip = pure.get("ip") or whois.get("ip") or info.get("ip")
    if not ip:
        raise ValueError("公网 IP 查询失败，请检查代理连接。")
    if whois.get("ip") != ip:
        whois = {}
    if info.get("ip") != ip:
        info = {}
    rdap = _fetch_json(f"https://rdap.org/ip/{ip}", proxy, 5)
    ip_ver = "IPv6" if ":" in ip else "IPv4"

    title("公网 IP", ip_ver)
    row("IP", paint(ip, FOREGROUND))

    title("IP属性", "IPPure")
    if not pure.get("ip"):
        row("状态", pure.get("error", "Unavailable"))
    else:
        def flag_value(key, yes, no):
            state = pure.get(key)
            return yes if state is True else no if state is False else "Unknown"

        pair(("IP来源", flag_value("isBroadcast", "广播IP", "原生IP")),
             ("IP属性", flag_value("isResidential", "住宅IP", "机房IP")))
        if pure.get("fraudScore") is not None:
            line()
            line(paint("IPPure 风险评分", FOREGROUND))
            _risk_bar(pure["fraudScore"])
        else:
            row("风险评分", "Unavailable")

    asn_num = pure.get("asn") or (whois.get("connection") or {}).get("asn")
    asn_org = pure.get("asOrganization") or (whois.get("connection") or {}).get("isp") or ""
    domain = (whois.get("connection") or {}).get("domain") or "—"
    start_ip, end_ip = rdap.get("startAddress"), rdap.get("endAddress")
    ip_range = f"{start_ip} - {end_ip}" if start_ip and end_ip else "—"

    title("ASN", f"AS{asn_num}" if asn_num else "")
    row("ASN", f"AS{asn_num} - {asn_org}" if asn_num else (asn_org or "—"))
    row("AS域名", domain)
    row("IP范围", ip_range)

    title("位置", "Multi-source GeoIP")
    def loc_line(source, cc, country, region, city):
        parts = [x for x in (country, region, city) if x]
        if not parts:
            return
        flag = _flag(cc)
        prefix = f"{flag} " if flag else ""
        row(source, prefix + ", ".join(parts))

    if pure.get("ip"):
        loc_line("IPPure", pure.get("countryCode"), pure.get("country"), pure.get("region"), pure.get("city"))
    if whois.get("success", True) and whois.get("country"):
        loc_line("IPWhois", whois.get("country_code"), whois.get("country"), whois.get("region"), whois.get("city"))
    if info.get("country"):
        loc_line("IPInfo.io", info.get("country"), pure.get("country") if info.get("country") == pure.get("countryCode") else info.get("country"), info.get("region"), info.get("city"))
    lat = lon = None
    for raw_lat, raw_lon in (
        (pure.get("latitude"), pure.get("longitude")),
        (whois.get("latitude"), whois.get("longitude")),
    ):
        if raw_lat is not None and raw_lon is not None:
            try:
                lat, lon = float(raw_lat), float(raw_lon)
                break
            except (TypeError, ValueError):
                pass

    coord_label = f"{lat:.2f}, {lon:.2f}" if lat is not None and lon is not None else "N/A"
    title("世界地图", coord_label)
    pin_country = pure.get("country") or whois.get("country") or ""
    pin_city = pure.get("city") or whois.get("city") or ""
    pin_label = ", ".join(x for x in (pin_country, pin_city) if x)
    if lat is not None and lon is not None:
        _world_map(lat, lon, pin_label)
    else:
        row("坐标", "未获取到经纬度")


def main():
    parser = argparse.ArgumentParser(description="Better Speedtest | 实时测速与公网 IP 查询")
    parser.add_argument("command", nargs="?", choices=["ip"], help="可选子命令：ip 显示公网 IP 详情与世界地图")
    parser.add_argument("-n", type=int, default=10, metavar="行数", help="采样行数，默认 10")
    options = parser.parse_args()
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if COLOR:
            import ctypes
            kernel = ctypes.windll.kernel32
            handle = kernel.GetStdHandle(-11)
            mode = ctypes.c_uint()
            if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel.SetConsoleMode(handle, mode.value | 4)
    if options.n < 1:
        parser.error("行数必须大于零")
    if sys.platform not in ("darwin", "linux", "win32"):
        parser.error("仅支持 macOS、Linux 和 Windows。")
    if sys.platform == "darwin" and not shutil.which("curl"):
        parser.error("需要安装 curl。")
    if sys.platform == "darwin" and options.command != "ip" and not shutil.which("networkQuality"):
        parser.error("找不到 networkQuality，请使用 macOS 12 或更高版本。")
    try:
        banner()
        if options.command == "ip":
            ip_page()
        elif sys.platform != "darwin":
            from . import portable
            device = portable.connection(sys.modules[__name__])
            portable.measure(sys.modules[__name__], options.n, device)
        else:
            device, wifi, system_route = connection()
            with ThreadPoolExecutor(max_workers=1) as pool:
                report = pool.submit(wifi_report, wifi) if wifi else None
                measure(device, options.n, system_route)
                if report:
                    wifi_details(wifi, report.result())
    except KeyboardInterrupt:
        sys.exit("\n测速已取消。")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit(f"测速失败：{error}")
    finally:
        if BOX:
            print(paint("╰" + "─" * (WIDTH - 2) + "╯", MUTED))


if __name__ == "__main__":
    main()
