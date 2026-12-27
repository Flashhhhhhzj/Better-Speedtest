# Better Speedtest

终端网络诊断工具。默认每秒采样一次，显示 10 行实时速度、延迟和测速汇总。支持 macOS、Windows 和 Linux，需 Python 3.10+。

## 安装

macOS 可通过 Homebrew 安装：

```sh
brew install Flashhhhhhzj/tap/better-speedtest
```

三端均可使用 pip 从 GitHub 安装：

```sh
python -m pip install https://github.com/Flashhhhhhzj/Better-Speedtest/releases/download/v0.2.2/better_speedtest-0.2.2-py3-none-any.whl
```

从源码目录运行 `python -m pip install .`。Windows 可用 `py -m pip install .`。建议使用虚拟环境，避免与其他同名命令冲突。

```sh
speedtest
speedtest -n 5
speedtest ip
```

## 测速方式

| 平台 | 测速服务 | 实时读数 | 延迟 |
| --- | --- | --- | --- |
| macOS | Apple networkQuality | 网卡总流量，包含后台应用 | ICMP 1.1.1.1 |
| Windows / Linux | Cloudflare speed.cloudflare.com | 选中网卡总流量，包含后台应用 | HTTP 往返时间中位数 |

macOS 需要系统自带的 networkQuality、curl 等工具。Windows 和 Linux 通过 Python 自动安装 requests 和 psutil。Windows 用 PowerShell、netsh 获取额外网络信息，Linux 可使用 iproute2 和 iwgetid。系统未提供的数据会省略。VPN 接口按名称识别，可能无法识别所有隧道。

Windows 和 Linux 同时运行两路下载和两路上传。单路传输中断时自动重试，连续失败最多重试 3 次。大数字显示 Cloudflare 测速流量除以实际采样时长，上传只统计服务器确认的请求。网卡均速单独显示。不同平台的测量方法不同，结果可能有差异。测速会消耗较多流量。

## 公网 IP 与隐私

使用 [IPPure](https://ippure.com/MyIP-Info-API) 查询出口 IP、风险分数和网络属性。风险分级和地图在本地绘制。IP 详情还会访问 IPWhois、IPInfo 和 RDAP，只有相同出口 IP 的定位结果会合并。第三方服务可看到请求出口 IP，RDAP 会收到待查询 IP。

macOS 使用系统代理设置。其他平台使用 Python 的默认代理设置，支持 HTTPS_PROXY、NO_PROXY 等环境变量。不同服务可能走不同代理规则。

## 许可

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)。
