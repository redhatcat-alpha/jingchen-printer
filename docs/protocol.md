# 精臣/NIIMBOT 标签打印机控制协议解析

- 目标样本：`jccloudprinter_6.7.4.apk`（精臣云打印 v6.7.4）
- 对应实现位置：加固 DEX 内的 **`com.gengcon.www.jcprintersdk`**（JC Printer SDK）
- 配套可执行编解码器：`scripts/niimbot_proto.py`

> 说明：APK 的 Java 代码被 SecNeo 壳 VMP 化，`Command` 等类的字节码无法从静态包里直接读出。本文的命令表和载荷格式来自三条互相独立的公开逆向资料（niimbluelib、hass-niimbot、niimbot-wiki），并用目标 APK 里可读的 SDK 类名/资源做了对应；V6 的增量部分公开资料未覆盖，需后续在 root 设备上 hook `DataSend` 或用 BLE HCI 抓包确认。

---

## 1. 目标 APK 中的协议栈在哪里

`classes.dex` 的明文字符串表里能读到整套 SDK 类名（VMP 只加密方法体，不隐藏类名/字段名字符串）：

| 类 | 作用（按命名推断） |
|---|---|
| `com.gengcon.www.jcprintersdk.JCPrintApi` / `JCAPI` | SDK 门面（`getInstance`、`initSdk`、`openPrinterByAddress`、`startPrintJob`、`commitData`…） |
| `controller/{Printer,AutoPrinter,OldPrinter,ThirdPrinter}` | 打印机控制器 |
| `data/AbstractPacket`、`data/NiimbotSppPacket` | 报文对象 / 新协议报文（SPP 表示串口/蓝牙串行包，帧结构与 BLE 相同） |
| `data/DataCheck` | 校验（XOR / CRC32） |
| `data/DataGenerator`、`data/DataProcess`、`data/DataSend`、`data/PrintData` | 组包、拆包/解析、发送、打印数据 |
| `printer/printtask/ProtocolV2PrinterTask` … `ProtocolV6PrinterTask` | 按协议版本划分的打印任务（**V2–V6**） |
| `printer/printtask/NiimbotPrinterTask`、`printer/{B1V3PrintTask,B3SPrintTask,CommonV6PrintTask,…}` | 各机型的打印时序 |
| `printer/{B1,B3S,B21,B32,D11,D110,D101,B16,B18,P1,H1,H10,…}/*InfoGetter/*InfoSetter` | 各机型的参数读/写 |
| `heartbeatutil/{HeartbeatThread,HeartBeatConstant}` | 0xDC 心跳线程与周期 |
| `canstant/{Command,Constant,ErrorCode,PrinterType}` | 命令 ID、常量、错误码、机型枚举 |
| `factory/printerfactory/*` | 机型工厂（含 Fust、Detong、SNBC、Zicox 等第三方 OEM） |
| `factory/connecttype/{BluetoothConnHelper,WiFiDeviceAttributes}` | BLE/SPP、WiFi 连接属性 |

对应的机型元数据在 APK 的 `assets/flutter_assets/assets/config/printerList.json`（81 个机型，含 model code、宽/高分毫米、`paccuracy` 8/9 档 = 203/300 dpi）。例如 `B1=4096`、`B21=768`、`D11=512`、`B3S=256/260/262`、`B18=3584`、`C1=5120`、`B1 Pro=4097`、`D110=2304/2305`、`B32=2049`、`H1=3840`、`P1=1024`、`M3=6400`——这些就是 `PrinterInfo(0x40)` 的 key 8 返回的 **model ID**。

### 1.1 分层

```
Flutter (niimbot_connector)  →  Android 插件 (nety)
        →  JCPrintApi / Printer controller
              →  PrintTask (ProtocolV2..V6，按机型/协议版本)
                    →  DataGenerator → NiimbotSppPacket（组帧）
                          →  BluetoothConnHelper(BLE/SPP) / JCWifiService
        ←  NiimbotSppPacket 解析 ← DataProcess ← 通知/读回调
```

### 1.2 传输层

| 传输 | 说明 |
|---|---|
| **BLE** | Service UUID `e7810a71-73ae-499d-8c15-faa9aef0c3f2`，Characteristic `bef8d6c9-9c21-4c9e-b632-bd58c1009f9f`；同一个特征既 write（带/不带响应）又 notify。也见过 Realtek 模块：Service `0000e0ff-3c17-d293-8e48-14fe2e4da212` / Char `0000ffe1-0000-1000-8000-00805f9b34fb`。 |
| **经典蓝牙 SPP** | RFCOMM 串口，**帧格式与 BLE 完全相同**，只是传输通道不同。 |
| **WiFi**（B21W/B32W/C2W 等） | 独立网络传输（MQTT/TCP 相关），不在本文范围。 |
| **USB**（电脑端/部分机型） | 串口（CDC）或打印服务，帧格式同为 55 55 帧。 |

**关键实现注意**：打印机不会把“一帧”对齐到“一次 notify”：

- 一次 notify 里可能有多帧；
- 一帧可能被拆到多次 notify；
- 请求/响应之间会插入主动上报帧（`0xD3`、`0xE0`、`0xD9` 等）。

所以接收端必须用滚动缓冲 + 按 `55 55` 头、长度字段切帧（见 `StreamParser`）。位图行（0x83/0x84/0x85/0x8D）是**单向**的（不等响应），需要按链路协商的 write size 分片写入（通常 ≤237 字节/片，未协商时 20 字节），并加短间隔（203 dpi 老机型约 10ms/片，300 dpi 机型可 0）。

---

## 2. 帧格式

### 2.1 标准帧（绝大多数命令）

```
+------+------+------+------+-----------+------+------+------+
| 0x55 | 0x55 | cmd  | len  | data[len] | bcc  | 0xAA | 0xAA |
+------+------+------+------+-----------+------+------+------+
```

| 字段 | 大小 | 说明 |
|---|---|---|
| Head | 2 | 固定 `55 55` |
| `cmd` | 1 | 请求/响应命令 ID |
| `len` | 1 | 数据长度，0–255 |
| `data` | len | 载荷；多字节整数除特别说明外均为**大端** |
| `bcc` | 1 | `cmd ^ len ^ data[0] ^ … ^ data[len-1]` |
| Tail | 2 | 固定 `AA AA` |

- 总长度恒为 `len + 7`。
- 例：`GetRfidInfo`：`55 55 1A 01 01 1A AA AA`（BCC = `1A^01^01 = 1A`）。
- 简单响应：`data = 01` 成功，`00` 失败。

### 2.2 16 位长度帧（仅 `0x8D` 灰度行）

```
| 55 55 | 8D | len_hi len_lo | data[len] | bcc | AA AA |
```

- 总长度 `L + 8`。
- **BCC = XOR( `8D`, `len_hi`, `len_lo`, data… )**（长度两个字节都参与异或）。
- 仅 `PrintBitmapRowGray (0x8D)` 使用，因为一行灰度数据可能 >255 字节。

### 2.3 CRC32 帧（固件升级命令）

```
| 55 55 | cmd | index_hi index_lo | len | data[len] | crc32 (4B, big-endian) | AA AA |
```

- 总长度 `L + 12`。
- `crc32` 覆盖范围：`cmd + index(2B) + len + data`（即从 cmd 到 data 末尾），CRC-32/IEEE（同 zlib.crc32）。
- 用于 `0x91/0x9B/0x9C/0x92`（TX）与 `0x90/0x9A/0x9D/0x9E`（RX）。`FirmwareChunk` 的 `index` 是 16 位分片号；其他 CRC32 包 index=0。

### 2.4 Connect 的特殊前缀

只有 `Connect (0xC1)` 在整帧前额外加一个字节 `0x03`：

```
03 55 55 C1 01 01 C1 AA AA
```

其它任何命令都没有这个前缀。

### 2.5 接收状态机要点

- 在缓冲里找 `55 55`；若校验失败，向后滑动 1 字节重新同步。
- 长度字段给出帧尾位置后再校验 Tail 和 BCC，避免把 payload 里的 `55 55` 误判为帧头。
- 固件/灰度帧要按命令 ID 选择不同解析分支（`0x8D` 用 16 位长度，固件命令用 CRC32 帧）。

---

## 3. 会话流程

### 3.1 Connect 与协议版本协商

1. 发 `Connect`（带 `0x03` 前缀）→ 等 `0xC2` 响应，`data[0]` 为结果：

| data[0] | 含义 |
|---|---|
| `0x00` | Disconnect（未连接） |
| `0x01` | Connected → 协议版本 `protocolVersion = 0` |
| `0x02` | ConnectedNew → `protocolVersion = 1` |
| `0x03` | ConnectedV3 → 继续发 `0xA5 PrinterStatusData`，从响应 `data[11]`、`data[12]` 解版本 |
| `0x5A` | 固件错误状态 |

2. `PrinterStatusData (0xA5 → 0xB5)`：构造 `55 55 A5 01 01 A5 AA AA`。响应中：
   - `n = data[11] * 100 + data[12]`（两位版本号，如 302 → 3.02）
   - `204 ≤ n < 300` → `protocolVersion = 3`
   - `300 ≤ n < 302` → `4`
   - `n ≥ 302` → `5`
   - 其它 → `0`
3. 目标 SDK 里还有 **`ProtocolV6PrinterTask`**（V2 文件也在），说明 newer firmware 存在 V6 任务；公开资料目前只验证到 V5，V6 的命令差异未公开。

**版本 → 打印序列**（社区验证结论，`niimblue-print-client`/`niimbluelib`）：

| protocolVersion | 打印任务 | 机型举例 |
|---|---|---|
| 0/1/2（老协议） | 老式 PrintStart（1 字节）/ 4 字节 PageSize 等 | D11、D110 老固件、B21 v1 |
| 3 | B1 任务（7 字节 PrintStart） | B1、B3S、B21 等 203 dpi 世代 |
| 4 | V4 任务（7 或 9 字节 PrintStart） | B1 Pro、B21 Pro、D110_M 等 300 dpi |
| 5 | 9 字节 PrintStart 世代 | D110M v4、B21_PRO 等 |
| 6 | 目标 SDK 有 `ProtocolV6PrintTask`，公开资料未覆盖 | 未知/新款 |

### 3.2 心跳

默认每 **2000 ms** 发送一次 `Heartbeat (0xDC)`：

| 类型值 | 名称 | 何时用 | 帧 |
|---|---|---|---|
| `0x01` | Advanced1 | `protocolVersion < 3` | `55 55 DC 01 01 DC AA AA` |
| `0x03` | PrinterInfo | 查询一次 | `55 55 DC 01 03 DC AA AA` |
| `0x04` | Advanced2 | `protocolVersion ≥ 3` | `55 55 DC 01 04 D9 AA AA` |

响应 ID 不固定为 +1：`0xDD`/`0xDE`/`0xDF`/`0xD9` 都可能，按 payload 类型区分：

- `0xDD`（Advanced1）：payload 长度随机型 10/13/19/20 字节，末尾附近是 `lidClosed`、`chargeLevel`、`paperInserted`、`paperRfidSuccess` 等；**有些机型 `lidClosed` 含义相反**（1=关盖）。
- `0xD9`（Advanced2，≥9 字节）：`data[0]` 电量、`[1]` 温度、`[3]` 仓盖(0=关)、`[4]` 纸张插入(0=已插入)、`[5]` 纸 RFID 成功(1=OK)、`[6]` 碳带 RFID、`[7]` 碳带插入、`[8]` WiFi RSSI…… 细节随固件版本略有偏移。
- `0xDE`（PrinterInfo）：payload 10 字节：硬件版本 u16、软件版本 u16、打印头宽度 u16（如 `01 80`=384）、打印精度（`02`=203dpi，`03`=300dpi）、对齐、支持 RFID、支持写 RFID；最后 1 字节是 BCC 前的校验和域（按帧格式）。

### 3.3 能力查询（0xAF → 0xBF）

请求：`55 55 AF 01 01 AF AA AA`。响应 payload 是一串 **TLV**：

```
[T:u8][L:u8][V:L bytes][T:u8][L:u8][V:L bytes]...
```

常用字段（完整表见 niimbot-wiki）：

| T | 名称 | 格式 |
|---|---|---|
| 0x04 | PrintheadDpi | u16 |
| 0x06 | BatteryRange | [max,min] |
| 0x07 | DensityRange | [max,min] |
| 0x08 | SpeedRange | [max,min] |
| 0x09 | SupportedLabelTypes | 4 字节位图 |
| 0x0A | PrintheadWidth | u16（px） |
| 0x0B | MaxPrintHeight | u16（px） |
| 0x10 | PrintProtocol | 位图 |
| 0x1E | MaxCompressLines | u16 |
| 0x20 | SixteenGrayMaxBuffer | u16 |
| 0x22 | ImageCompressSupport | 位图 |
| 0x23 | MaxImageCompressBytes | u32 |

---

## 4. 命令 ID 总表

以下表由 niimbluelib 的 `RequestCommandId`/`ResponseCommandId` 与 hass-niimbot 的实测表整理。**TX** 客户端→打印机，**RX** 打印机→客户端。

### 4.1 打印流程

| TX | 名称 | RX | 载荷/说明 |
|---|---|---|---|
| `01` | PrintStart | `02` | 1 / 2 / 7 / 9 字节，见 5.1 |
| `03` | PageStart | `04` | `01`（9 字节 PrintStart 世代可省略） |
| `13` | SetPageSize | `14` | 2 / 4 / 6 / 9 / 13 / 45 字节，见 5.2 |
| `15` | PrintQuantity | `16` | `u16` 份数 |
| `20` | PrintClear | `30` | `01`；老 D11 世代专有 |
| `83` | PrintBitmapRowIndexed | 无（单向） | 黑点 ≤6 时的索引行 |
| `84` | PrintEmptyRow | 无（单向） | `row:u16, repeat:u8` |
| `85` | PrintBitmapRow | 无（单向） | 完整点阵行 |
| `86` | PrinterCheckLine | `D3` | `row:u16, 01`；每 200 行一次（打印机也会主动发 `D3`） |
| `87` | CompressCommand | 无 | 压缩行/命令（u16 长度） |
| `8A` | PrintBitmapRowDoubleColor | 无 | 双色（黑/红）行 |
| `8D` | PrintBitmapRowGray | 无 | 16 级灰度行（u16 长度帧） |
| `A6` | Pause | `B6` | 暂停 |
| `A7` | CompressImage | 无 | 压缩大图块（u32 长度） |
| `DA` | CancelPrint | `D0` | `01` |
| `E3` | PageEnd | `E4` | `01` |
| `F3` | PrintEnd | `F4` | `01`；`F4` 的 data[0]=01 表示完成/已接受，00 表示尚未完成/拒绝（不同文档措辞不同，**建议轮询**直到 01） |

### 4.2 参数设置

| TX | 名称 | RX | 载荷 |
|---|---|---|---|
| `21` | SetDensity | `31` | `u8` 浓度（常见 1–5，300dpi 机型可到 14；以能力查询为准） |
| `22` | SetPrintSpeed | `32` | `u8` 速度（常见 0–4/0–2） |
| `23` | SetLabelType | `33` | `u8` 标签类型（1 间隙、2 黑标、3 连续、4 打孔、5 透明、6 PVC、10 黑标+间隙、11 热缩管） |
| `26` | SetLanguageType | `36` | `u8` |
| `27` | SetAutoShutdownTime | `37` | `u8`（1–4 档） |
| `2C` | SetPrintMode | `3C` | 热敏/热转印等 |
| `2D` | SetLabelMaterial | `3D` | 标签材质 |
| `2E` | SetVolumeLevel | `3E` | `u8` 音量 |
| `2F` | SetAntiSetter | `3F` | 防伪/防串设置 |
| `1E` | SetReversePrinterFeed / MarginTop | `1E`/`1F` | 回退走纸 / 顶边距 |
| `58` | SoundSettings | `68` | `category,item,value` |
| `59` | GetPaperInfo | `69` | 取纸张/RFID 信息（V4+） |
| `5C` | HalfCut | `6C` | 半切 |
| `5A` | PrintTestPage | `6A` | `01` |
| `8E` | LabelPositioningCalibration | `8F` | `u8` |
| `0E` | TubeSettings | `0E` | 管材设置（C1 等） |
| `0F` | TubeTypeAndWidth | `0F` | 管型/宽度 |
| `28` | PrinterReset | `38` | `01` |

### 4.3 信息查询

| TX | 名称 | RX | 载荷 |
|---|---|---|---|
| `C1` | Connect | `C2` | `01`，整帧前加 `03` |
| `40` | PrinterInfo | `40+key` | `u8 key`，见 4.4 |
| `A3` | PrintStatus | `B3` | `01`；响应 ≥4 字节（见 5.6） |
| `A5` | PrinterStatusData | `B5` | `01`；含协议版本 |
| `AF` | GetPrinterCapabilities | `BF` | `01`；TLV 响应 |
| `DC` | Heartbeat | `DD/DE/DF/D9` | 类型 1/3/4 |
| `07` | PrinterConfig2 | `08` | 设置时间/压缩模式等 |
| `09` | GetKeyFunction | `0A` | 按键功能 |
| `0B` | AntiFake | `0C` | `01` 长查 / `02` 短查 |
| `0D` | GetPrintQuality | `0D` | 请求/响应同 ID |
| `11` | SetCurrentTimeFormat | `11` | 设置时间格式 |
| `12` | GetCurrentTimeFormat / 模板信息 | `12/11` | |
| `17` | GetTemplateHistory | `17/63` | |
| `19` | GetPrinterUsage | `19` | |
| `05` | PrinterLog | `06` | |
| `C3` | GetPrinterFree | `C4` | |
| `89` | GetCompress | `88` | 压缩支持/状态 |
| `A1` | SetPrinterConfigurationWifi | `B1` | |
| `A2` | GetPrinterConfigurationWifi | `B2` | |

### 4.4 PrinterInfo（0x40）的 key

| key | 字段 | 响应 ID | 响应数据 |
|---|---|---|---|
| `01` | Density | `41` | u8 |
| `02` | Speed | `42` | u8 |
| `03` | LabelType | `43` | u8 |
| `04` | PrintheadWidth | `44` | u16 |
| `05` | PrintAccuracy(DPI) | `45` | u8（2=203dpi，3=300dpi） |
| `06` | Language | `46` | u8 |
| `07` | AutoShutdownTime | `47` | u8 |
| `08` | **ModelId** | `48` | 1–2 B（1 字节时 `[VV 00]`） |
| `09` | SoftwareVersion | `49` | 2 B，格式随机型 |
| `0A` | BatteryChargeLevel | `4A` | u8 0–4（0/25/50/75/100%） |
| `0B` | SerialNumber | `4B` | ≥8B 为 ASCII，否则前 4 字节 hex |
| `0C` | HardWareVersion | `4C` | 2 B |
| `0D` | BluetoothAddress | `4D` | 6 B（部分机型字节序相反） |
| `0E` | PrintMode | `4E` | u8 |
| `0F` | Area | `4F` | 未知 |

### 4.5 RFID / 固件 / 其他

| TX | 名称 | RX | 说明 |
|---|---|---|---|
| `1A` | RfidInfo | `1B` | 标签/纸卷 RFID（长度因耗材而异） |
| `1C` | RfidInfo2 | `1D` | 碳带 RFID |
| `54` | RfidSuccessTimes | `64` | 标签读取成功计数 |
| `70` | GetVolumeLevel **或** WriteRFID | `71` | 同 ID 复用，按上下文区分 |
| `F5` | StartFirmwareUpgrade | `F6` | `[major, minor]`，CRC32 帧 |
| `91` | FirmwareCrc | 无 | `u32 CRC32`，CRC32 帧 |
| `9B` | FirmwareChunk | 无 | `index=chunk no`，≤200 B 数据，CRC32 帧 |
| `9C` | FirmwareNoMoreChunks | 无 | `01` |
| `92` | FirmwareCommit | 无 | `01` |
| — | （RX） | `90` | 打印机请求整包 CRC |
| — | （RX） | `9A` | 打印机请求指定 index 分片 |
| — | （RX） | `9D` | 校验结果（`data[0]=1` OK） |
| — | （RX） | `9E` | 刷写结果（`data[0]=1` OK） |
| — | （RX） | `DB` | PrintError，`data[0]` 为错误码 |
| — | （RX） | `E0` | 页面索引通知（u16 页号），主动上报 |
| — | （RX） | `C6` | 超时重置（常出现在 `D3` 前） |
| — | （RX） | `00` | 该机型/固件不支持此命令 |

---

## 5. 关键载荷格式

### 5.1 PrintStart（0x01 → 0x02）

| 变体 | 机型 | 载荷 |
|---|---|---|
| 1 字节 | D110 老固件、OldD11、B21 v1 | `01` |
| 2 字节 | 部分老机型 | `pages:u16` |
| 7 字节 | B1 及以后 203dpi/部分 300dpi | `pages:u16, 00 00 00 00, pageColor:u8` |
| 9 字节 | D110M v4、B21_PRO 等 | `pages:u16, 00 00 00 00, pageColor:u8, speed:u8(0=质量/慢,1=速度/快), flag:u8` |

`pageColor`：`0` 单色、`1` 双色（黑/红）、`2` 备用单色、`3` 16 级灰度。

### 5.2 SetPageSize（0x13 → 0x14）

| 变体 | 载荷 |
|---|---|
| 2B | `rows:u16` |
| 4B | `rows:u16, cols:u16` |
| 6B | `rows:u16, cols:u16, copies:u16`（**B1 及以后推荐用 6B**） |
| 9B | `rows:u16, cols:u16, copies:u16, size:u16, divide:u8` |
| 13B | `rows, cols, copies, cutHeight:u16, cutType:u8, 00, sendAll:u8, partHeight:u16` |
| 45B | 13B 结构 + 32 字节 serial（剪切/分页扩展） |

- 单位是**像素（点）**：`pixels = round(mm × dpi / 25.4)`，203dpi 约 8 点/mm，300dpi 约 11.8 点/mm。
- `cols` 不得超过打印头像素宽度（B1 203dpi = 384，B1 Pro 300dpi = 567 等；以能力查询 `0x0A` 为准）。

### 5.3 位图行（0x85 / 0x84 / 0x83）

像素每行按 **MSB 优先**打包，`1` = 黑（加热），`0` = 白。宽度向上补到 8 的倍数。

**PrintEmptyRow `0x84`**（空白行，单向）：

```
55 55 84 03 [row_hi row_lo] [repeat] BCC AA AA
```

**PrintBitmapRow `0x85`**（完整行，单向）：

```
55 55 85 LL [row_hi row_lo] [C1 C2 C3] [repeat] [pixel bytes…] BCC AA AA
```

- 行号 `row` 从 0 开始，`repeat` 1–255（相同行可合并重复）。
- 3 字节黑点计数区（两种模式）：
  - **split**（默认，当行字节数 ≤ printhead_px/8 时）：把整行按打印头三等分，`C1/C2/C3` 分别是三段内的黑点数（各 ≤255）。
  - **total**（行更宽/显式指定时）：`00, low(total), high(total)`（niimbluelib 与 hass-niimbot 实现一致）。
  - 一些固件对全 0 的计数区也能正常工作（AndBondStyle 代码注释），但推荐按上面规则填。
- 例（`row=0`，行数据 `FF 00 DF 0F` → 32 像素中 19 黑，repeat=1，split 模式）：
  `55 55 85 0A 00 00 13 00 00 01 FF 00 DF 0F <BCC> AA AA`（wiki 示例的 LL=0x0A；BCC 需按公式计算）。

**PrintBitmapRowIndexed `0x83`**（黑点 ≤6 时使用，单向）：

```
55 55 83 LL [row_hi row_lo] [C1 C2 C3] [repeat] [index:u16]… BCC AA AA
```

每个黑点位置的 x 坐标用 `u16` 表示。黑点数 >6 时不能用（有固件会掉电/重启）。

### 5.4 16 级灰度行（0x8D，16 位长度帧）

`pageColor=3` 启用灰度。payload 以子命令开头：

- `0x84` 空白行：`84 [row:u16] [repeat:u8] [00]`
- `0x86` 数据行：`86 [row:u16] [repeat:u8] [RC:u8] [RUNS…] [DATA…]`

- 每个点 4 bit（0 白 … 15 黑），**高半字节在前**：`byte=(level[2n]<<4)|level[2n+1]`；宽度需为偶数。
- 可用 RLE：把连续相同的点折算成 `run`（长度 8–254、偶数），描述符 2 字节：`run[0]=runLen | ((dataPos>>8)&1)`，`run[1]=dataPos&0xFF`；`dataPos` 是 DATA 区的 9 位字节下标。`RC` 是 RUNS 的**字节数**（=2×run 数）。不想做 RLE 时直接 `RC=0` 送全量 DATA 也合法（包会更大）。
- 灰度亮度：`level = clamp(round((1 - Y/255)*15), 0, 15)`，`Y = 0.299R+0.587G+0.114B`。

### 5.5 双色行（0x8A，黑/红，单向）

```
55 55 8A LL CC [subcmd] …
```

- `CC=0x03` 数据模式：`CC, row:u16, repeat:u8, mask[len], colormask[非零块…]`（mask 位=1 表示非白；color 位 0=黑、1=红，仅对 mask 非零的 8 像素块追加）。
- 也可用 `CC` 选择空/黑/红/混合并内嵌子命令 `0x84/0x83/0x85`（见 wiki 的 `PrintBitmapRowDoubleColor`）。
- 一般单色打印用不到；`PrintStart.pageColor=1` 才会进入双色页模式。

### 5.6 打印状态与错误

**PrintStatus `0xA3 → 0xB3`**（响应最少 4 字节，常见 8/10 字节）：

```
B3 LL [pageIndex:u16] [printProgress:u8] [feedProgress:u8] [err?] …
```

- `pageIndex`：当前页（u16）
- `printProgress`：0–100%
- `feedProgress`：该页走纸进度（0–100，部分机型范围不是 0–100）
- 10 字节版本最后带 error code（非 0 会另发 `0xDB`）。

**PrintError `0xDB`**：`data[0]` 是错误码：

| 码 | 名称 | 含义 |
|---|---|---|
| 01 | CoverOpen | 开盖 |
| 02 | LackPaper | 缺纸 |
| 03 | LowBattery | 电量低 |
| 04 | BatteryException | 电池异常 |
| 05 | UserCancel | 用户取消 |
| 06 | DataError | 数据错误 |
| 07 | Overheat | 打印头过热 |
| 08 | PaperOutException | 走纸异常 |
| 09 | PrinterBusy | 忙 |
| 0A | NoPrinterHead | 无打印头 |
| 0B | TemperatureLow | 温度过低 |
| 0C | PrinterHeadLoose | 打印头松动 |
| 0D | NoRibbon | 无碳带 |
| 0E | WrongRibbon | 碳带不对 |
| 0F | UsedRibbon | 碳带用完 |
| 10 | WrongPaper | 纸张不对 |
| 11 | SetPaperFail | 设置纸张类型被拒 |
| 12 | SetPrintModeFail | |
| 13 | SetPrintDensityFail | |
| 14 | WriteRfidFail | |
| 15 | SetMarginFail | |
| 16 | CommunicationException | |
| 17 | Disconnect | |
| 18 | CanvasParameterError | |
| 19 | RotationParameterException | |
| 1A | JsonParameterException | |
| 1B | B3sAbnormalPaperOutput | |
| 1C | ECheckPaper | |
| 1D | RfidTagNotWritten | |
| 1E–21 | 浓度/模式/材质相关的“不支持/错误” | |
| 22 | NotSupportWrittenRfid | |
| 32/33 | IllegalPage / IllegalRibbonPage | |
| 34 | ReceiveDataTimeout | |
| 35 | NonDedicatedRibbon | 非原装碳带 |
| FF | Unknown | 客户端兜底 |

### 5.7 PrintEnd 的语义

- `F3 → F4`：`F4` 的 `data[0]`，hass-niimbot 的描述是 **01=print finished（已接受），00=still printing（未就绪）**；部分资料写成 00=refused。工程上按“轮询直到 01，否则查 `A3/DB`”处理最稳。

---

## 6. 一次完整打印的推荐时序

以 B1/B3S 这类 protocolVersion 3/4 的 203dpi 机型为例（20×50mm 标签）：

```
1. Connect                   03 55 55 C1 01 01 C1 AA AA
   ← C2 [01|02|03]
   若为 03：发 A5 → 解析 protocolVersion
2. Heartbeat(类型按版本)      每 2s 一次
3. 可选：0xAF 能力查询 / 0x40 读参数 / 0x1A 读 RFID
4. SetDensity (0x21)          如 5
5. SetLabelType (0x23)        1=间隙纸
6. PrintStart (0x01)          7 或 9 字节
   ← 02
7. PageStart (0x03)           01   （9B 世代可省）
   ← 04
8. SetPageSize (0x13)         rows, cols, copies（6 字节）
   ← 14
9. 逐行/压缩发送位图：
     0x84 空行 / 0x85 完整行 / 0x83 索引行（≤6 黑点）
     / 0x8D 灰度行（灰度页）/ 0x87/0xA7 压缩
     每 200 行会收到 0x86 的 D3 检查点
10. PageEnd (0xE3) → E4
11. 轮询 PrintStatus (0xA3) 或等心跳
12. PrintEnd (0xF3) → F4; data[0]=01 完成
    （期间如收到 DB → 按错误码处理；DA → 取消）
```

对 9 字节 `PrintStart` 世代，第 7 步 `PageStart` 常被省略，直接 `SetPageSize` 后发位图。

---

## 7. 可直接运行的示例（来自 `scripts/niimbot_proto.py`）

```
Connect:            03 55 55 C1 01 01 C1 AA AA
Get serial:         55 55 40 01 0B 4A AA AA
Set density 5:      55 55 21 01 05 25 AA AA
Heartbeat Adv1:     55 55 DC 01 01 DC AA AA
Heartbeat Adv2:     55 55 DC 01 04 D9 AA AA
PrintStart(7B,1p):  55 55 01 07 00 01 00 00 00 00 00 07 AA AA
PageStart:          55 55 03 01 01 03 AA AA
SetPageSize 384x40: 55 55 13 06 01 80 00 28 00 01 BD AA AA
Empty row 0 x2:     55 55 84 03 00 00 02 85 AA AA
Gray blank row 4x2: 55 55 8D 00 05 84 00 04 02 00 0A AA AA
Gray row 0x0102:    55 55 8D 00 09 86 01 02 01 00 12 34 56 78 08 AA AA
PageEnd:            55 55 E3 01 01 E3 AA AA
PrintEnd:           55 55 F3 01 01 F3 AA AA
FirmwareCrc:        55 55 91 00 00 04 12 34 56 78 18 C5 1C 42 AA AA
```

`scripts/niimbot_proto.py` 已包含：

- `frame()/connect_frame()`：主帧、16 位长度帧、CRC32 帧、Connect 前缀
- `StreamParser`：notification 流重组（多帧/半帧/重同步）
- 全部命令 ID 枚举、心跳/状态/版本/密度/标签类型/份数/页大小/行/灰度/固件等构造器
- `decode "<hex>"` 十六进制解码、`demo` 打印以上示例

使用示例：

```powershell
python scripts\niimbot_proto.py demo
python scripts\niimbot_proto.py decode "55 55 1a 01 01 1a aa aa"
python scripts\niimbot_proto.py build-density 5
# 在代码中：
from niimbot_proto import *
p = StreamParser()
frames = p.feed(notify_bytes)
```

---

## 8. 如何在目标设备上进一步确认（推荐顺序）

1. **BLE HCI snoop（无需 root 也能试）**：开发者选项 → 开启“蓝牙 HCI 信息收集日志”，用精臣云打印连一次真实打印机并打印一张小标签，`adb bugreport` 取出 `btsnoop_hci.log`，用 Wireshark 按 `btatt` / 特征 UUID `bef8d6c9…` 过滤，即可看到 App 实际下发的每一帧；对照本文的命令表验证版本（尤其 V6）。
2. **root 后 Frida hook**（按前一份 ROOT_GUIDE 解锁后）：
   - hook `com.gengcon.www.jcprintersdk.data.DataSend` / `NiimbotSppPacket` 的构造与发送方法，打印 `cmd`、`payload`；
   - 或 hook `com.gengcon.www.jcprintersdk.canstant.Command` 的静态字段（读取真实命令常量值）；
   - 也可 hook `DataProcess` 的解析入口看响应结构。
3. **有真实打印机时**：用 `scripts/niimbot_proto.py` 先发 `Connect/0xA5` 验证版本，再按第 6 节时序打印；从 `Get serial`（`0x40 0x0B`）开始最安全（只读）。

---

## 9. 参考来源

- [MultiMote/niimbluelib](https://github.com/MultiMote/niimbluelib)：`src/packets/commands.ts`、`packet_generator.ts`、`packet.ts`、`print_tasks/*`
- [eigger/hass-niimbot](https://github.com/eigger/hass-niimbot)：`docs/protocol.md`、`docs/printing.md`、`docs/device-info.md`、`docs/rfid.md`、`niimprint/printer.py`
- [MultiMote/niimbot-wiki](https://github.com/MultiMote/niimbot-wiki)：`docs/interfacing/proto.md`（命令载荷细节、灰度/压缩/能力表）
- [AndBondStyle/niimprint](https://github.com/AndBondStyle/niimprint)：`niimprint/printer.py`、`packet.py`
- [iosandrod/niimblue-print-client](https://github.com/iosandrod/niimblue-print-client)：JC Printer SDK 3.x API 分析与 `niimbotProtocol.ts`
- 以上文档与代码的本地副本在 `protocol_refs/`

> 免责声明：协议命令表来自公开逆向资料，V6 及个别机型（Fust/Detong/SNBC/Zicox 等 OEM）可能有差异；对真实打印机做写操作（打印、写 RFID、刷固件）前先在只读查询命令上验证版本与能力。
