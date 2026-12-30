# Third-party notices

本仓库的代码与文档以 MIT License 发布，但包含/参考了以下第三方作品：

## 随仓库分发的库（`web/lib/`）

| 组件 | 版本 | 许可 | 说明 |
|---|---|---|---|
| [JsBarcode](https://github.com/lindell/JsBarcode) | 3.11.6 | MIT | CODE128 条码渲染，`web/lib/JsBarcode.all.min.js`（保留原始版权头） |
| [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) | 1.4.4 | MIT | QR Code 生成，`web/lib/qrcode.js`（保留原始版权头） |
| `web/lib/models.js` | — | 数据 | 模型 ID → 机型名 / DPI 提示，由目标 APK `assets/flutter_assets/assets/config/printerList.json` 转换而来（80 个 model code） |

## 协议逆向参考资料（未复制其源代码）

本仓库的 `docs/protocol.md` 与 `scripts/niimbot_proto.py` 的命令 ID、帧格式和载荷布局整理自以下公开逆向项目，特此致谢：

- [MultiMote/niimbluelib](https://github.com/MultiMote/niimbluelib) — TypeScript 协议库（`commands.ts`、`packet_generator.ts` 等）
- [MultiMote/niimbot-wiki](https://github.com/MultiMote/niimbot-wiki) — 协议文档（`docs/interfacing/proto.md`）
- [eigger/hass-niimbot](https://github.com/eigger/hass-niimbot) — Home Assistant 集成与协议文档、打印时序实现
- [AndBondStyle/niimprint](https://github.com/AndBondStyle/niimprint) — Python 打印客户端
- [iosandrod/niimblue-print-client](https://github.com/iosandrod/niimblue-print-client) — JC Printer SDK 3.x API 分析

以上项目仅作为协议事实与文档结构的参考；本仓库的 Python/JS 代码为独立实现。若引用项目的许可条款适用于相关协议文档内容，请以各自仓库为准。

## 目标应用

「精臣云打印」Android 应用及其 SDK（`com.gengcon.www.jcprintersdk`）版权归武汉精臣智慧标识科技有限公司所有。本仓库不包含该 APK 的二进制文件或反编译产物。
