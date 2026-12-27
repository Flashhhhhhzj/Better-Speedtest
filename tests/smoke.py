"""Exercise the installed command without logging network identifiers."""
import subprocess
import sys


def check(args, expected):
    result = subprocess.run(["speedtest", *args], capture_output=True, timeout=60)
    output = result.stdout.decode("utf-8", errors="replace")
    if result.returncode or not all(item in output for item in expected):
        raise SystemExit(f"{sys.platform}: {args} failed (exit {result.returncode})")
    print(f"{sys.platform}: {args} OK")


check(["ip"], ["公网 IP", "世界地图"])
expected = ["测速结果", "下载:", "上传:", "MB/s", "节点:", "网卡均速"]
if sys.platform != "darwin":
    expected += ["实时流量", "HTTP RTT:Median"]
check(["-n", "3"], expected)
