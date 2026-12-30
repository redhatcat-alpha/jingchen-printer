# jingchen-printer

**精臣（NIIMBOT）标签打印机协议研究 · Web Bluetooth 打印控制台 · Python 协议编解码器**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)

基于对「精臣云打印」Android **v6.7.4** 的静态分析（SecNeo 加固 DEX 中的 `com.gengcon.www.jcprintersdk`）与公开逆向资料整理。
已在一台 **D11_Pro**（型号 ID `531`，300 dpi，打印头 144 px，协议 **v5**）上打通 Web Bluetooth 连接、握手与打印全流程。

![Web 控制台](docs/images/web-ui.png)

## 功能

- **Web 打印控制台**（`web/`，纯静态单页、无构建步骤）
  - Web Bluetooth 连接 NIIMBOT 打印机（Service `e7810a71-…c3f2` / Characteristic `bef8d6c9-…9f9f`）
  - 自动 `Connect(0xC1)` 握手、协议版本协商（v0/v1/v3/v4/v5）、读取能力 TLV 与型号 ID
  - **所见即所得设计区**：主画布即设计区；工具箱按钮引入 文本 / CODE128 一维码 / 二维码 / 图片 / 整图标签；**点击选中、拖动调整位置**，右侧「属性」面板修改内容、坐标、字体、字号、尺寸、填充方式等
  - **多标签设计**：顶部标签页可同时设计多个标签（＋ 新标签 / 复制标签 / 删除），可分别「打印当前标签」「打印全部标签」或对当前标签批量打印
  - **整图标签**：上传图片直接作为整张标签；支持 完整显示 / 裁剪填满 / 拉伸填满
  - **文本字体**：内置 微软雅黑 / 黑体 / 宋体 / 楷体 / 仿宋 / 等线 / Arial / Times New Roman / Courier New，并支持上传 `.ttf/.otf/.woff/.woff2` 自定义字体
  - **批量打印**：一行一条记录（逗号/Tab 分隔），在文本/条码/二维码中用 `{{1}}`、`{{2}}`…、`{{item}}`、`{{index}}` 引用字段，逐条渲染打印
  - 按协议代际自动选择打印序列：**V4**（7B PrintStart + PageStart + 6B PageSize）与 **V5**（9B PrintStart + 9B PageSize + 跳过 PageStart）
  - 打印机异常反推：窄幅打印头自动适配标签尺寸（如 D11_Pro 144px@300dpi → 12.2×30mm 窄标签模板）
  - 通信日志（TX/RX 十六进制）、诊断导出、诊断自动上传（`POST /diag`）
- **Python 协议编解码器**（`scripts/niimbot_proto.py`，无第三方依赖）
  - 组帧/解帧：标准帧、16 位长度帧（0x8D 灰度）、CRC32 帧（固件）、Connect `0x03` 前缀
  - `StreamParser`：处理 BLE notify 的多帧合并/半帧拆分/重同步
  - 常用命令构造器：握手、心跳、参数设置、PrintStart（1/2/7/9B）、SetPageSize（2/4/6/9B）、位图/灰度行、PageEnd、PrintEnd、固件分片等
  - 命令行：`demo`、`decode "<hex>"`、`build-density N`
- **文档**：`docs/protocol.md`（帧格式、命令表、打印时序、位图/灰度/双色编码、状态与错误码）、`docs/reverse-engineering.md`（APK 结构与加固分析脱敏版）

## 快速开始：Web 控制台

```powershell
cd web
python server.py          # http://127.0.0.1:8000
```

用 **Chrome / Edge** 打开 <http://localhost:8000/printer.html>，点击「连接打印机」，在弹窗中选中你的 NIIMBOT。

- Web Bluetooth 需要安全上下文：`http://localhost` 可用，`file://` 不行。
- 电脑没有蓝牙时：手机 Chrome 打开，先 `adb reverse tcp:8000 tcp:8000`，再访问 `http://localhost:8000/printer.html`。
- 修改页面后按 `Ctrl+F5` 强制刷新（服务端对 HTML 设置了 `Cache-Control: no-store`）。
- 使用步骤：连接 → 自动握手/读能力 → 设置标签尺寸/浓度/份数/标签类型 → 编辑内容 → 「打印标签」。
- 诊断：连接成功/失败、打印结束/出错会自动 POST 到 `/diag`，保存于 `web/diag/<时间>_<事件>.json`；日志区也有「导出诊断」。

更多说明见 [web/README.md](web/README.md)。

## 快速开始：Python 协议库

```powershell
python scripts/niimbot_proto.py demo
python scripts/niimbot_proto.py decode "55 55 1a 01 01 1a aa aa"
python scripts/niimbot_proto.py build-density 5
```

在代码中使用：

```python
from niimbot_proto import *

assert connect_frame().hex() == "035555c10101c1aaaa"

p = StreamParser()
frames = p.feed(notify_bytes)          # notify_bytes: bytes from BLE notification
for f in frames:
    print(f.cmd, f.payload)

# 例：7 字节 PrintStart，一页
print_start(variant=7, pages=1).hex(" ")
```

## 协议速览

```
标准帧:  55 55 | cmd | len | data[len] | BCC | AA AA
BCC    = cmd ^ len ^ data[0] ^ ... ^ data[len-1]      总长 = len + 7

灰度 0x8D: 55 55 | 8D | len:u16 | data | BCC | AA AA   （BCC 含长度两字节）

固件 CRC32: 55 55 | cmd | index:u16 | len | data | crc32:u32 | AA AA

Connect: 03 | 55 55 C1 01 01 C1 AA AA                （唯一带 0x03 前缀的命令）
```

- 协商：`C1 → C2`（`01`=v0、`02`=v1、`03`=ConnectedV3 → 再发 `A5`，由 `B5` 的 `data[11]`、`data[12]` 算版本：`204–299→v3`、`300–301→v4`、`≥302→v5`）。
- 打印（v3/v4）：`SetDensity(21) → SetLabelType(23) → PrintStart 7B → PageStart(03) → SetPageSize 6B → 0x84/0x85 行 → PageEnd(E3) → PrintEnd(F3→F4)`。
- 打印（v5）：`SetDensity → SetLabelType → PrintStart 9B → Heartbeat(0xDC) → SetPageSize 9B → 行数据 → PageEnd → PrintEnd`。
- 位图行 `0x85`：`row:u16 | C1 C2 C3 | repeat | pixels`；像素 MSB 优先、1=黑；空行用 `0x84`；黑点 ≤6 可用 `0x83` 索引行。
- 完整命令表、灰度 `0x8D` RLE、双色 `0x8A`、能力 TLV、错误码见 [docs/protocol.md](docs/protocol.md)。

## 已验证范围

| 项目 | 结果 |
|---|---|
| 设备 | D11_Pro（BLE 名 `D11_Pro-…`，型号 ID `531`） |
| 能力 | 300 dpi / 打印头 144 px / 最大高 2400 px / 浓度 1–5 |
| 协议 | 协商 `C2 03` + `B5` → **v5** |
| 打印流程 | `PrintStart 9B → 02 01`、`SetPageSize 9B → 14 01`、`E4 01`、`F4 01`（done=true） |
| 布局 | 144×354 px = 12.2×30 mm，178 帧，全部帧 BCC 校验通过 |

> 其它机型（B1 / B21 / B3S / B32 / D110 等）按同一协议族的公开资料实现，但尚未逐一实机验证。协议 v6 的增量公开资料未覆盖（目标 APK 中确实存在 `ProtocolV6PrinterTask`）。

## 仓库结构

```
.
├─ README.md
├─ LICENSE
├─ THIRD_PARTY_NOTICES.md
├─ docs/
│  ├─ protocol.md               # 完整协议说明
│  ├─ reverse-engineering.md    # APK 逆向分析（已脱敏）
│  └─ images/web-ui.png
├─ scripts/
│  └─ niimbot_proto.py          # Python 协议编解码器
├─ tests/
│  ├─ test_niimbot_proto.py     # 协议单测（CI 运行）
│  └─ test_web_page.py          # Playwright 页面冒烟测试（可选）
├─ web/
│  ├─ printer.html              # 单页 Web Bluetooth 控制台
│  ├─ server.py                 # 静态服务 + POST /diag
│  ├─ README.md
│  └─ lib/                      # models.js / JsBarcode / qrcode-generator
└─ .github/workflows/ci.yml
```

## 限制与注意

- Web 端只实现了 **1-bit 单色行**（0x84/0x85）；灰度 0x8D、双色 0x8A、压缩 0x87/0xA7、RFID 写、固件升级尚未接入页面（协议文档与 Python 编解码器中已有灰度帧构造器）。
- 页面按 `Connect` 的协商结果自动选用 V4/V5 流程，也可在「高级协议选项」手动覆盖版本与 PrintStart 变体。
- 标签宽会被限制到打印头像素宽以内；能力读取后若超宽会自动适配（窄幅机型套用窄标签模板，可能覆盖默认示例内容）。
- `web/` 的诊断上传与导出仅写入本地目录，不会发送到任何服务器。
- 仅用于互操作性与安全研究，请仅在你有权使用的设备上测试。刷机/写 RFID/升级固件有风险。

## 参与

欢迎提交其它机型的实测反馈、`Connect/PrinterStatusData/PrinterCapabilities` 的原始十六进制、蓝牙 HCI 抓包或改进 PR。提交前请运行：

```powershell
python -m unittest discover -s tests -v
```

## 许可

本项目代码与文档以 [MIT License](LICENSE) 发布。第三方库与参考资料见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

> 非官方项目，与武汉精臣智慧标识科技有限公司（NIIMBOT）无关联。所有产品名、商标归其各自所有者。
