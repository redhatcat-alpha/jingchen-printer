# NIIMBOT Web 打印页面使用说明

单文件页面 `printer.html`（无构建步骤），通过 **Web Bluetooth** 直连精臣/NIIMBOT 标签打印机：
连接 → 握手/协议版本协商 → 读能力/型号 → 可视化定义内容 → 栅格化 1-bit 点阵 → 按 0x85/0x84 行指令打印。

## 运行

```powershell
cd web
python server.py          # 绑定 127.0.0.1:8000；额外支持 POST /diag 保存诊断
# 浏览器打开 http://localhost:8000/printer.html ，修改页面后按 Ctrl+F5 强制刷新
```

页面会在连接成功/失败、打印结束/出错时自动把诊断（机型、版本、能力、参数、日志）POST 到 `/diag`，服务端保存为 `web/diag/<时间>_<事件>.json`；也可以点日志区的「导出诊断」下载 JSON。

- 必须使用 **Chrome / Edge**（桌面 Windows 10+，或 Android Chrome）；Safari/Firefox 不支持 Web Bluetooth。
- `http://localhost` 属于安全上下文，可直接用 Web Bluetooth；不要用 `file://` 打开（部分接口不可用）。
- 当前电脑没有蓝牙适配器时：用 Android 手机 Chrome，USB 连电脑后执行
  `adb reverse tcp:8000 tcp:8000`，手机 Chrome 打开 `http://localhost:8000/printer.html` 即可（手机上 localhost 同样是安全上下文）。

## 使用步骤

1. **连接打印机**：点「连接打印机」，在浏览器弹窗里选择你的 NIIMBOT（按服务 UUID `e7810a71-…c3f2` 过滤；搜不到点「显示全部 BLE 设备」）。
2. 页面会自动发送 `Connect(0xC1)`：
   - `C2 01`→v0、`C2 02`→v1、`C2 03`→再发 `A5` 从 `B5[11..12]` 解出 v3/v4/v5；
   - 随后发 `AF` 读能力（DPI、打印头像素、浓度范围等），发 `40 08` 读型号 ID。
3. **设标签**：宽/高（mm）、DPI（自动或手动）、打印头 px（自动或手动）、浓度、份数、标签类型（1=间隙纸，最常用）、阈值。
   - 标称 40×30mm @203dpi = 320×240 px；标签像素宽会被限制在打印头 px 内。
4. **设计区域**（主画布）：
   - 工具箱按钮引入 文本 / 一维码（CODE128）/ 二维码 / 图片 / 整图标签；新元素会自动选中并在右侧显示属性。
   - 在画布上**点击**元素选中（蓝色虚线框），**按住拖动**调整位置（mm 坐标实时更新）；右侧「属性」面板可改内容、X/Y、字体、字号、宽高、填充方式等。
   - 未选中任何元素时，右侧显示当前标签名称与图层列表（点击图层也可选中元素），并可重命名标签。
   - 「＋ 整图标签」：上传一张图片直接作为整张标签（自动铺满画布；可在属性里切换「完整显示 / 裁剪填满 / 拉伸填满」）。
   - 「＋ 上传字体」：支持 `.ttf/.otf/.woff/.woff2` 自定义字体（FontFace 本地加载）；文本元素的「字体」下拉框可选 默认/微软雅黑/黑体/宋体/楷体/仿宋/等线/Arial/Times New Roman/Courier New + 自定义字体。
5. **多标签设计**：设计区顶部标签页可「＋ 新标签」「复制标签」「删除当前标签」，点击标签切换编辑；每个标签有独立元素集合，共用标签尺寸/打印设置。
6. **批量打印**（左侧第 3 节）：一行一条记录，列用逗号或 Tab 分隔；在文本 / 二维码 / 一维码内容里写 `{{1}}`、`{{2}}`… 引用列，`{{item}}` = 整行，`{{index}}` = 行号；逐条渲染并打印当前标签。
7. **打印按钮**：
   - 「🖨 打印当前标签」打印当前标签；「🖨 打印全部标签」按标签顺序逐个打印；「批量打印」对当前标签按数据行逐条打印。
   - 流程：`SetDensity → SetLabelType → PrintStart → PageStart → SetPageSize → 位图行 → PageEnd → PrintEnd 轮询`；日志区显示每条 TX/RX 十六进制，中途可按「取消打印」或 `Esc`。

## 页面实现的协议范围

- 帧：标准 `55 55 cmd len data BCC AA AA`、16 位长度帧（解析器支持 0x8D）、CRC32 帧（解析器支持固件响应）。
- 握手：`Connect`（前缀 0x03）、`PrinterStatusData` 版本解析、`GetPrinterCapabilities` TLV、`PrinterInfo` 型号/能力读取。
- 参数：`SetDensity(0x21)`、`SetLabelType(0x23)`、`SetPageSize(0x13)`（v3+ 发 6 字节 rows/cols/copies；v<3 发 4 字节 + `PrintQuantity`）。
- 打印（按协议代际自动选流程，也可在「高级协议选项」覆盖协议版本）：
  - **V3/V4**：`PrintStart(0x01)` 7B → `PageStart(0x03)` → `SetPageSize(0x13)` 6B(rows,cols,copies) → 位图行 → `PageEnd(0xE3)` → `PrintEnd(0xF3→F4)` 轮询；
  - **V5**（协商版本 ≥5 或手动覆盖为 5）：`PrintStart(0x01)` **9B** → 心跳 → 跳过 `PageStart` → `SetPageSize(0x13)` **9B**(rows,cols,copies,some_size=0,is_divide=0) → 位图行 → `PageEnd(0xE3)` → 等 1s → `PrintEnd` 轮询；
  - 老协议 v0 自动用 1B PrintStart、v1 用 2B PrintStart、4B PageSize(+`PrintQuantity`)；
  - 位图行 `0x84` 空行 / `0x85` 完整行（split/total 计数模式）；`CancelPrint(0xDA)`。
- 内容：文本（字体可选/可上传自定义字体、字号 px、粗体、对齐、框宽、行距、多行）、CODE128（JsBarcode 3.11.6）、QR（qrcode-generator 1.4.4，纠错 M）、图片（完整/裁剪/拉伸、整图标签）、批量记录变量替换（`{{1}}`…/`{{item}}`/`{{index}}`）。
- 日志：所有上下行帧十六进制，便于对照 `../docs/protocol.md`。

## 真机验证记录（2026-12-30，D11_Pro）

- 设备：`D11_Pro-I610010017`，型号 ID `531`，协商协议 **v5**，能力：**300 dpi / 打印头 144 px / 最大高 2400px / 浓度 1–5**。
- V5 流程握手与下发均成功（`C2 03`、`B5`、`BF`、`48 02 13`、`02 01`、`14 01`、`E4 01`、`F4 01`，done=true）。
- 最初“打不出来”的原因：页面默认标签是 40×30mm，但 D11_Pro 打印头只有 144px@300dpi（约 12.2mm），40mm 宽的内容被裁剪到最左 12mm，二维码/条码都在裁剪区外；同时能力栏渲染里有一个 `escapeHtml` 未定义的 JS 错误导致连接提示“连接失败”。
- 已修复：`esc()` 替换 `escapeHtml`；新增 `autoFitLabel()` —— 能力读取后若标签宽 > 打印头可打印宽度，自动把标签宽改为 12.2mm、套用 12×30mm 窄标签模板（文本+7.2mm 二维码+10×6.6mm 条码），并在日志/toast 提示。已验证生成的画布为 144×354px、178 帧、BCC 全部有效。

## 尚未实现 / 需要注意

- **仅 D11_Pro 已完成实机验证**：D11_Pro（型号 531，v5，300dpi，144px）已验证通过；其它机型（B1/B21/B3S 等）基于公开逆向资料与协议单测，尚未逐一实机验证。页面冒烟测试见 `tests/test_web_page.py`。
- 只实现了 **1-bit 单色行**（0x84/0x85）；未实现双色 0x8A、灰度 0x8D、压缩 0x87/0xA7、RFID 写、固件升级。
- 未实现 `0x83` 索引行优化（黑点 ≤6 时会走 0x85，功能正常，只是包略大）。
- 老机型（v0/v1，如旧 D11）的 `PrintStart`/`PageSize` 变体可能需在「高级协议选项」手动切换；V6 协议公开资料未覆盖，若协商出 v5 而实际是 V6 固件，打印流程可能不被支持。
- BLE 写分片默认 20 字节、间隔 3ms（适配默认 ATT MTU 23 的保守值）；如出现丢数据可增大间隔，若已确认 MTU 较大可把分片调到 200 左右加速。
- Windows 的 Web Bluetooth 需要系统蓝牙适配器；无蓝牙的台式机请按上面用 Android Chrome + `adb reverse`。

## 文件

| 文件 | 说明 |
|---|---|
| `printer.html` | 页面本体（内联 JS/CSS） |
| `lib/models.js` | 从 APK `printerList.json` 生成的 model ID→名称/DPI 提示表（80 个 code） |
| `lib/JsBarcode.all.min.js` | CODE128 条码（v3.11.6，MIT） |
| `lib/qrcode.js` | QR 码生成（qrcode-generator 1.4.4，MIT） |
| `../tests/test_web_page.py` | 可选 Playwright / headless Chrome 冒烟测试（无 Playwright 时自动跳过） |
