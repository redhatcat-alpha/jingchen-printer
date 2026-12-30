# 精臣云打印（NIIMBOT）Android v6.7.4 逆向分析报告

- 分析日期：2026-12-30
- 样本：`jccloudprinter_6.7.4.apk`
- 结论一句话：**这是一个「SecNeo/DexHelper 壳 + Flutter AOT + Capacitor + DCloud uni-app」混合架构的标签打印 App；Android 原生 DEX 被 VMP 化，Flutter 侧（libapp.so）未加固，是静态情报的主要来源。**

---

## 1. 样本来源与完整性

| 项目 | 值 |
|---|---|
| 应用名 / 包名 | 精臣云打印 / `com.gengcon.android.jccloudprinter` |
| versionName / versionCode | `6.7.4` / `612181746` |
| 文件大小 | 174,109,317 字节（约 166.0 MiB） |
| MD5 | `E796177B5F1F4BF410383B4A2188CA34` |
| SHA-256 | `879A0A9A2A271AECDBB30822A40D6FE6BE29DB958D4BEB6DE883E821B84C6BCC` |
| minSdk / targetSdk / compileSdk | 24 / 36 / 36 |
| ABI | arm64-v8a、armeabi-v7a（无 x86/x86_64） |
| 下载渠道 | 应用宝页面 v6.7.4 元数据（appid 52761138，更新 2026-12-23，apk_size=174109317，md5 一致） |
| APK 直链 | `https://imtt.dd.qq.com/16891/apk/E796177B5F1F4BF410383B4A2188CA34.apk?fsname=com.gengcon.android.jccloudprinter.apk` |
| 来源页 | https://sj.qq.com/appdetail/com.gengcon.android.jccloudprinter |

**签名证书**（`META-INF/KEY0.RSA`）：

- Subject = Issuer = `CN=jingchen, OU=jingchen, L=wuhan, ST=wuchang`，序列号 `3d8202c`
- 有效期：2018-03-10 13:58:12 → 2043-03-04 13:58:12（CST）
- 算法：SHA256withRSA，2048 位 RSA
- SHA-1：`38:AD:A2:F3:9F:DD:53:9F:59:77:5F:B4:17:58:DD:BA:70:50:65:CE`
- SHA-256：`A2:8D:F9:B4:69:EF:FD:88:CE:AA:5E:2E:D3:B6:6F:41:64:88:64:94:64:D9:BF:66:52:6E:4D:8E:D1:13:F0:A4`

---

## 2. 应用架构

Manifest 中 `android:name="com.secneo.apkwrapper.AW"`，属于壳的代理 Application；壳内常量 `H.APPNAME` 指向真实入口 **`com.gengcon.android.jccloudprinter.App`**（`applicationInit`、`onCreate` 等 Kotlin 协程类名在 DEX 字符串中可见）。`AppComponentFactory` = `com.secneo.apkwrapper.AP`，另有占位 `ContentProvider` `com.secneo.apkwrapper.CP`。

| 层 | 证据 | 说明 |
|---|---|---|
| 原生 Android（Kotlin/Java） | `classes.dex`（38.2 MB）、`AndroidManifest.xml` 中 127 个 Activity、大量 `melon.south.com.*`、`com.niimbot.*`、`com.gengcon.*` 类 | 业务模块：登录、打印、模板、商城、VIP、商品库、Excel、WebView、扫码等；被 SecNeo 加固 |
| Flutter（AOT） | `lib/arm64-v8a/libapp.so`（35.7 MB）、`libflutter.so`、`assets/flutter_assets/`、`flutterEmbedding=2`、`FlutterBoostActivity` | 大量主业务页面已经迁到 Flutter（C1、eTag、模板画布、打印设置、登录等），Dart 代码字符串与源文件路径明文保留 |
| Capacitor | `assets/capacitor.config.json`（appId=`com.gengcon.android.jccloudprinter`，appName=`Niimbot`，webDir=`dist`）、`capacitor.plugins.json` | 注册 18 个 Capacitor 插件（Camera、Filesystem、Geolocation、PushNotifications、Clipboard、Browser…） |
| DCloud / uni-app | `assets/uni-jsframework.js`、`uni-jsframework-vue3.js`、`assets/data/dcloud_properties.xml`、`assets/static.txt` / `static_service.txt`、`niimbot://app/uniapp?appId=__CAP__SPR889G&path=print/goods` | uni-app 运行时与原生插件注册清单，承载小程序/内嵌页 |
| WebView / 文档 | `assets/pdfjs/*`、`assets/WebViewJavascriptBridge.js`、`assets/native-bridge.js`、`gt4.js`（极验）、`libwbsafeedit*` | PDF 预览、H5 桥、极验验证码 |
| 打印原生引擎 | `libniimbot_canvas_image.so`（15.9 MB，Skia/OpenCV/条码绘制，JNI 类 `com.niimbot.canvas.image.NBCanvasImageApi`）、`libskia.so`、`libopencv_*.so`、`libbarhopper_v3.so`（MLKit 条码）、`libscannative.so` | 标签画布渲染、图像处理、条码识别 |

**其他关键原生库**：`libkit.so`（5.6 MB）、`libniimbot_excel.so`、`libniimbot_lego.so`、`libniimbot_netal.so`（Rust/Flutter 插件，体积很小可能是壳）、`libmmkv.so`、`libisar.so`（Flutter Isar 数据库）、`libmsc.so`（讯飞语音）、`libsls_producer.so`（阿里云日志）、`libBugly*.so`、`libsentry*.so`、`libxcrash*.so`、`libgtc4core.so`（极验）、`libyogacore.so`、`libdexjni.so` / `libDexHelper.so` / `libdexvmp.so`（加固）。

---

## 3. 加固与保护机制分析

### 3.1 SecNeo / DexHelper（娜迦系）壳

`classes.dex` 头部数据：

| 字段 | 值 |
|---|---|
| dex magic | `dex\n037\0` |
| file_size | 38,265,924（等于整个文件） |
| string_ids / type_ids / proto_ids | 272 / 81 / 68 |
| field_ids / method_ids | 22 / 164 |
| class_defs | **5** |
| data_off + data_size | 3,988 + 13,456 = 17,444 |

- jadx 只能还原 5 个壳类：`com.secneo.apkwrapper.{a, AP, AW, CP, H}`，以及自动生成的 `R.java`；真实业务类全部不可见。
- 17,444 字节之后到文件末尾是附加数据：偏移约 17,452 处出现 **`dexdata0`** 标记，文件最后 4 字节为 **`fdex`**（偏移 38,265,920）。
- 追加区熵分布交替（1.3–8.0），内部可看到大量明文类名（共提取 1,159 个 `Lcom/gengcon/...`、`Lcom/niimbot/...`、`Lmelon/south/...` 类引用，见 `dex_classes.txt`）以及大量明文方法名，说明该区是原 DEX 的字符串/结构 + 加密/虚拟化后的代码段。
- 壳内 `H.java` 中硬编码：`APPNAME=com.gengcon.android.jccloudprinter.App`、`ACFNAME=androidx.core.app.CoreComponentFactory`、`ISSOPHIX="###SOPHIX###"`、`HAVEX86`、`HAVEX8664`；并实现 `Iii1Iii1IIIi1()` 读取 `/proc/self/status` 的 **`TracerPid`** 做反调试，`hn()` 为 native 初始化。
- 加固 so（`libDexHelper.so` 983 KB、`libdexjni.so` 2.18 MB、`libdexvmp.so` 519 KB，另有 `libDexHelper-x86.so`、32 位版本）的 ELF section 名被破坏/混淆（section 名重复为 ELF magic），`.dynsym` 为空、符号被剥离，属于典型的反静态分析处理。
- 壳的 Application/Provider 会在进程启动早期加载并解密原 DEX（应用内存中执行），推测通过 `InMemoryDexClassLoader`/`DexClassLoader` + native 代码执行。

### 3.2 证书固定（network_security_config.xml）

- `<base-config cleartextTrafficPermitted="true">`：全局明文 HTTP 被允许（应用内明文 SDK 需要）。
- `*.jc-test.cn`、`*.niimbot.com` 两个 domain-config 关闭明文，并配置了两组 SHA-256 SPKI pin：
  - jc-test.cn：`Of3hZyKRbHHkghQZRY+uasuHcgIzXVUIbB3yeEYzYCk=`、`zi+5CDJZ1BfTMpBXl7CcGJXkP52eBIiiRrGymczcZoQ=`
  - niimbot.com：`EHFKQLIcQ8ATJtR1+k6Zc3JrV3Nlzm42ah6buscuIm8=`、`7ckjQGRxYv4jUYhGcw5WRP1mKp8PocBzWAIyhWh5EdE=`
- `debug-overrides` 信任 user CA，但该配置只在 `android:debuggable=true` 时生效，**Release 包抓包仍会被 pin 拦截**；需要 Frida/SSL unpinning 或 patch 网络栈。

### 3.3 给后续动态解壳的参数

- 只提供 arm64-v8a / armeabi-v7a，**没有 x86_64**，需要 ARM 真机或支持 ARM 转译的模拟器。
- 应用有 `TracerPid` 反调试，建议真机 root + Magisk/Zygisk 隐藏、Late attach，或使用改名 frida-server；启动即 attach 可能触发壳检测。
- 推荐工具路径：
  1. root 真机安装 APK 并启动，`frida-dexdump -U -f com.gengcon.android.jccloudprinter`（或 BlackDex 类工具）内存搜索 `dex\n` magic dump 内存 DEX；
  2. `jadx -d jadx_full dumps/*.dex` 打开还原后的 DEX；
  3. Flutter 部分用 `blutter` 对 `lib/arm64-v8a/libapp.so` + `libflutter.so` 生成符号与伪代码（本次已先用 strings 做静态抽取，见下）。
- 完整解壳不在本次静态分析中完成——环境中没有连接设备/模拟器（`adb devices` 为空）。

---

## 4. 权限与组件攻击面

### 4.1 权限（Manifest 中 48 条声明，47 个唯一）

| 类别 | 权限 |
|---|---|
| 网络/连接 | INTERNET、ACCESS_NETWORK_STATE、CHANGE_NETWORK_STATE、ACCESS_WIFI_STATE、CHANGE_WIFI_STATE、CHANGE_WIFI_MULTICAST_STATE |
| 蓝牙（打印核心） | BLUETOOTH、BLUETOOTH_ADMIN、BLUETOOTH_CONNECT、BLUETOOTH_SCAN、BLUETOOTH_ADVERTISE |
| 定位 | ACCESS_COARSE_LOCATION、ACCESS_FINE_LOCATION（蓝牙扫描/配网） |
| 相机/麦克风 | CAMERA、RECORD_AUDIO、FLASHLIGHT |
| 存储/媒体 | READ_MEDIA_IMAGES、READ_EXTERNAL_STORAGE、WRITE_EXTERNAL_STORAGE |
| 设备/敏感读取 | READ_PHONE_STATE、CALL_PHONE、READ_LOGS、READ_CLIPBOARD_IN_BACKGROUND、DETECT_SCREEN_RECORDING |
| 悬浮窗/前台/录屏 | SYSTEM_ALERT_WINDOW、SYSTEM_OVERLAY_WINDOW、FOREGROUND_SERVICE、FOREGROUND_SERVICE_SPECIAL_USE、FOREGROUND_SERVICE_MEDIA_PROJECTION、WAKE_LOCK、RECEIVE_BOOT_COMPLETED |
| 通知/推送 | POST_NOTIFICATIONS、VIBRATE、JPUSH_MESSAGE、MIPUSH_RECEIVE、各厂商 push 权限、PROCESS_PUSH_MSG、PUSH_PROVIDER |
| 计费/广告 | com.android.vending.BILLING、AD_ID、BIND_GET_INSTALL_REFERRER_SERVICE |

另：`usesCleartextTraffic="true"`、`allowBackup="false"`、`extractNativeLibs="true"`、`largeHeap="true"`；`requestLegacyExternalStorage=true`。

### 4.2 组件数量

| 类型 | 数量 | exported=true |
|---|---|---|
| activity | 127 | 15（另 2 个 activity-alias） |
| service | 30 | 8 |
| receiver | 26 | 7 |
| provider | 22 | 1（不含 AndroidX startup 等未显式导出的） |

### 4.3 值得关注的导出组件

- **`com.gengcon.android.jccloudprinter.LaunchActivity`**：MAIN/LAUNCHER，`singleTask`。
- **`com.gengcon.android.jccloudprinter.LaunchFromWebActivity`**：exported=true、无权限；`VIEW` + `BROWSABLE`，仅限定 `niimbot` scheme（无 host/path 限制）→ 外部任意 App/网页可触发 `niimbot://...` 深链，Flutter 侧识别的路由包括：
  `niimbot://app/home_scan`、`/cable`、`/cable/new`、`/etag`、`/eTag`、`/state_grid_electric_power`、`/c1`、`/C1`、`/vip?popSku=1`、`/sceneCanvas/`、`/NewIndustryTemplate`、`/doseCalculator`、`/uniapp?appId=__CAP__SPR889G&path=print/goods` 等。
- **`com.niimbot.storelibrary.excel.activity.ExcelHookActivity`**：exported=true、无权限；接收 `VIEW` + `file`/`content` scheme，MIME 含 `application/octet-stream`、`application/vnd.ms-excel`、`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`、`image/*` 等 → 外部可向其投递文件，建议作为重点测试入口（路径/URI 权限、解析器健壮性）。
- **`com.jc.repositories.webview.library.view.JCWebViewActivity`**：exported=true、无权限；action `melon.south.com.storelibrary.store.WebActivity` → 外部显式/隐式启动 WebView，若 URL 参数可控则为开放重定向/JS Bridge 面。
- **`com.jarvan.fluwx.wxapi.FluwxWXEntryActivity2`**、`com.gengcon.android.jccloudprinter.wxapi.WXEntryActivity` / `WXPayEntryActivity`（alias）：微信回调入口，exported。
- **推送 SDK 导出项**：`cn.jpush.android.ui.{PopWinActivity,PushActivity,JNotifyActivity}`、`cn.android.service.JTransitActivity`、`com.xiaomi.mipush.sdk.NotificationClickedActivity`、`com.xiaomi.mipush.sdk.PushMessageHandler`、`com.nimmbot.business.livecode.service.CapAppEventService`、华为 `PushMsgReceiver`/`PushReceiver`（受 `PROCESS_PUSH_MSG` 权限保护）、`com.huawei.hms.support.api.push.PushProvider`（authority `…huawei.push.provider`，未设 permission）。
- 三方登录/支付回调：`com.tencent.tauth.AuthActivity`（QQ 登录 scheme）、`com.linecorp.linesdk.auth.internal.LineAuthenticationCallbackActivity`（`lineauth`）、`com.facebook.CustomTabActivity`、`com.alipay.sdk.app.{PayResultActivity,AlipayResultActivity}`。

> 以上为攻击面清单而非已证实漏洞；本次未做设备端动态验证。

---

## 5. 网络与后端接口（来自 libapp.so / classes.dex 字符串）

### 5.1 基础地址

| 环境 | 地址 |
|---|---|
| 生产 API | `https://print.niimbot.com/api`（classes.dex 中还有 `http://print.niimbot.com/api`） |
| 生产 GraphQL | `https://print.niimbot.com/graphql/` |
| 生产 GraphQL WebSocket | `wss://print.niimbot.com/graphql` |
| 测试 API/GraphQL | `https://print.jc-test.cn/api`、`https://print.jc-test.cn/graphql/`、`wss://print.jc-test.cn/graphql` |
| 生产 H5/说明页 | `https://print.niimbot.com/h5#/...`（vipAgreement、autopay、fontUploadNotice）、`https://n.niimbot.com/...`、`https://potato.niimbot.com/#/niim/docs/...`、`https://jc-common-data-oss.niimbot.com/chenyin/agreement/dist/index.html#/{license,privacy}` |
| 其他生产域名 | `ashop.niimbot.com`、`bpa.niimbot.com`、`op.niimbot.com`、`aliyunfc.niimbot.com`、`oss-print.niimbot.com`、`oss.niimbot.com`、`membership-rights.niimbot.com`、`oss-niimbot-print.niimbot.com`、`shop.jc-saas.com` |
| 测试/预发域名 | `*.jc-test.cn`：`print`、`ashop`、`bpa`、`feiyu`、`op`、`kalimdor`（`/drawboard`、`/drawboard-idm`）、`n`、`oss-print-fat`；`op.jc-dev.cn`、`openshop.jc-dev.cn`、`oss-print-fat` |

### 5.2 接口路径（共抽取 142 条，完整见 `api_paths.txt`）

- **OAuth/登录/账号（Flutter 侧）**：`/oauth/SIM`、`/oauth/code`、`/oauth/fast`、`/oauth/one-code`、`/oauth/social`、`/oauth/password`、`/oauth/account/bind`、`/oauth/account/merge`、`/oauth/account/merge/{view,check}`、`/oauth/device/{bind,login,login/history,login/log}`、`/oauth/scan-code/{confirm,cancel,scanned}`、`/oauth/third-party/scan/status`、`/oauth/sendVerifyCode`、`/oauth/email/verify-code`、`/oauth/uid/verify-code`、`/oauth/operate/code`、`/oauth/operation-code`、`/oauth/check/account`、`/oauth/unbind-social`、`/oauth/logout`、`/oauth2/token`；`/client/user/index`、`/user/{logout,update,privilege,privacy}`、`/user/change/phone`、`/user/check/phone`、`/user/password/setting`、`/user/reset-region-time`。
- **模板/画布**：`/template/create`、`/template/update`、`/template/delete`、`/template/updateName`、`/template/existsName`、`/template/myList`、`/template/ids?ids=`、`/template/searchSharedToMe`、`/template/getUserRecentTemplate`、`/template/uploadUserRecentTemplate`、`/template/getCustomTemplate/`、`/template/getCloudTemplateByScanCode`、`/template/share/{code/decode,shareEncode}`、`/template/templateUpdateStatus`、`/v2/user-templates/`、`/industryTemplate/{page,search,search-histories,sizes,categories,template/,ai/layout,ai/recommendations,etag/*}`。
- **云盘/文件夹**：`/user/cloudFolder/{create,delete,rename,moveTemplete,lists?shared=1}`、`/user/cloudFile/{create-cloud-file,data,delete}`、`/user/cloudFile/{id}`、`/shared-assets/folders`、`/shared-inbox/{folders,user-templates/}`。
- **商品库/自定义存储**：`/product/custom-fields`（及 `/:id`）、`/product/customStorage`（`/applist`、`/batchDelete`、`/batchUpdate/userCategory`、`/goodsCount`、`/scanCode/v2`、`/updateAppGoodsInfo`、`/uploadByCloudFileIdv2`、`/user/goods/list`、`/userUploadGoodsConfirmV2`）、`/user-commodity/categories`、`/user-datasource/{clone,delete,v2}`、`/user-resource/resource/...`。
- **打印/设备/耗材**：`/printer/configureMqttConnection`、`/printer/querySessions`、`/printer/partialUpdateSession?id=`、`/printed/record/report/secure`、`/labels/tube/scanBarcode`、`/rfid/cloud-delivery-config/match`、`/applet/eTag/save`。
- **支付/VIP/活动**：`/order/pay/request`、`/order/pay/status`、`/vip/guide/view`、`/vip/probation/...`、`/activity/device/activity/{probation,qualification}`、`/shop/product-info`、`/shop/user/cart/add`、`/shop/user/order/lastInfo`、`/material-borders/vip-ids`、`/materialLib/get/vip-ids`。
- **系统/配置**：`/system/app/config`、`/system/applet/configs`、`/system/region-code`、`/system/regions`、`/system/server/time`、`/system/shieldReflex`、`/system/statistics/paperUsedQuantity`、`/api/system/user/stgStrategyConfig`、`/system/user/stgStrategyConfig`、`/daily/user-system-config`、`/ocr/user-usage-info`、`/suggestion/industryTemplateRequest`、`/api/content/guidePage/list`。

### 5.3 GraphQL 与请求层特征

- `libapp.so` 中可见 URL：`https://print.niimbot.com/graphql/`、`wss://print.niimbot.com/graphql`、测试 `https://print.jc-test.cn/graphql[/,]`、`wss://print.jc-test.cn/graphql`；字符串 `GraphQLDioEncryptionInterceptor`、`GraphQLCache`、`GraphQLClient`、`GraphQLWebSocketChannel`。
- 找到的 GraphQL operation 原文较少（多数可能是动态拼装/压缩），可见：`mutation logout($deviceIdentify:String!)`、`mutation bindAccount($account:String,$code:String!,$regionCode:String)`、`mutation sendUIDVerifyCode($uid:String!)`、`query getAccountList($provider:String)`。
- Dio 拦截器栈命名：`AuthInterceptor`、`NiimbotHttpEncryptInterceptor`、`GraphQLDioEncryptionInterceptor`、`ServerTimeInterceptor`、`NiimbotHttpCacheInterceptor`、`RequestDeduplicationInterceptor`、`NetworkCircuitBreakerInterceptor`、`OutOfServiceInterceptor`、`ShopInterceptor` → 请求存在**签名/加密 + 服务器时间校验 + 熔断/去重**，普通抓包重放不可行。
- User-Agent 结构（字符串中留存的样例）：`AppId/com.suofang.jcbqdy OS/ios AppVersionName/6.1.5 Model/iPhone-11 SystemVersion/14.6 DeviceId/EA400739-C714-45B2-9A73-100B8AAEBFC1 referer/CP001Mobile`；另有 `niimbot-user-agent`、`DeviceId/`、`AppId/` 等片段，说明请求头携带 AppId/OS/版本/机型/设备 ID。
- 本地存储/缓存路径：`/JCPrintCache/Image/{Template/ninePatch/screenshots,ImportImage,OriginImage,CropImage}`、`/data/user/0/com.gengcon.android.jccloudprinter/files/font_manager/custom_and_vip/`；本地 DB/缓存：Isar、Hive、sqflite、shared_preferences；离线模板/字体：`assets/flutter_assets/assets/config/*`。

---

## 6. Flutter 业务逻辑地图（libapp.so 字符串）

对 `lib/arm64-v8a/libapp.so` 提取到 156,986 条 ≥4 字节 ASCII 串，`package:` 源文件路径仍然保留，可直接还原模块结构（完整清单见 `dart_modules.txt`）：

| Dart 包 | 作用（由类名推断） |
|---|---|
| `text` | 主 App（782 处源文件路径）：首页、C1 管道打印机、线缆标签、eTag 电子标签、商品库、扫码、登录、打印历史、设置、VIP、模板、设备等 |
| `niimbot_flutter_canvas` | 标签画布编辑器（元素/属性面板/数据源/Excel 导入/条码/RFID 绑定/字体/图片/PDF/行业模板） |
| `niimbot_template` | 模板模型与解析（TemplateData、Element、InputArea、Excel sheet 等） |
| `niimbot_scene_engine` | 场景引擎（表单、场景配置、内置能力） |
| `niimbot_print_setting_plugin` | 打印设置/打印流程/固件升级/打印策略/检查 |
| `niimbot_connector` | 打印机连接（蓝牙/WiFi/自动重连/设备卡片/硬件型号） |
| `niim_login` | 登录 SDK（手机号/邮箱/一键登录/第三方/设备登录/地区选择/账号合并/注销） |
| `niimbot_http` | 网络层（Dio 封装、拦截器、缓存、UA、JSON 解析、错误码） |
| `niimbot_cache_manager` / `niimbot_tiny_canvaskit` / `niimbot_excel` / `niimbot_log_plugin` / `niimbot_sls_flutter` / `niimbot_print_strategy` / `niimbot_intl` / `niimbot_mobile_ui` / `niimbot_platform_adapter` | 缓存/耗材/字体、CanvasKit 轻量画布、Excel、日志上报（阿里云 SLS）、国际化、UI、平台适配 |
| 三方 | `dio`、`graphql`/`gql`、`web_socket_channel`、`isar`、`hive_ce`、`sqflite`、`pointycastle`、`encrypt`、`crypto`、`sentry_flutter`、`flutter_quill`、`pdfx`、`excel`、`mobile_scanner`、`flutter_inappwebview`、`wechat_assets_picker`、`fluwx`、`tencent_kit`、`flutter_facebook_auth`、`google_sign_in`、`flutter_line_sdk`、`sign_in_with_apple`、`permission_handler`、`flutter_boost` 等 |

**功能页面/流程（`text/pages` 下可见）**：

- **C1 管道打印机**：`pages/C1/{view,controller,model,manager,quill}`（耗材选择、模板编辑、序列号/符号字库、打印偏移校准、C1 分享模板）。
- **线缆标签**：`pages/cable/*`、`pages/canvas/cable_*`（cable_canvas、paper_guard、template_source、server_rules）。
- **eTag / NFC 电子标签**：`pages/etag/{home,goods_select,template_select}`（NFC 读写、设备模型、商品选择、模板同步）。
- **扫码与扫码登录**：`pages/scan_label_code/*`、`pages/scan/scan_code_login_*`、`pages/scan/auth_login_api.dart`。
- **登录/账号中心**：`pages/login/*`（手机号、密码、设备登录、账号历史、切换账号）、`pages/user/*`（绑定/换绑手机与邮箱、改密、注销账号、账号合并）。
- **打印设置与历史**：`pages/printer_setting/short_press_key_function*`、`pages/print_history/*`、`niimbot_print_setting_plugin`（打印进度、纸张、固件升级、打印检查）。
- **模板/行业模板/画布**：`niimbot_flutter_canvas`、`pages/industry_template` 相关、`layout_forge`、`pages/canvas/scene`（dose 场景、鼻喷、国家电网模板 `state_grid_electric_power`）。
- **会员/支付**：原生 `com.niimbot.viplibrary.*`（VipActivity、NiimbotPayActivity、VipPromotionCodeActivity）、Flutter 侧 `/order/pay/request`、`/vip/*`。
- **内嵌小程序/网页**：`pages/canvas/mini_app_launch.dart`、`niimbot://app/uniapp?appId=__CAP__SPR889G`、`FlutterChannelRegister.requestDataFromMiniProgram`、`FlutterBoostActivity`。

**与原生交互的通道线索**：`FlutterChannelRegister`（Kotlin 类名，方法名可见 `getDeviceHardWareModel`、`getDeviceSeries`、`getLiveCodeDetail`、`goodsMixTemplate`、`writeEtagScreen`、`requestDataFromMiniProgram`…）、`MethodChannelDeviceInfo`、`MethodChannelPackageInfo`、`MethodChannelTencentKit`、`BoostChannel`、`NativeRouterApi`/`FlutterRouterApi` pigeon 通道。

---

## 7. 第三方 SDK 与硬编码配置

### 7.1 SDK 清单（Manifest / assets / 类名证据）

- **推送**：极光 JPush（`cn.jpush.*`、`JPUSH_APPKEY`）、小米 MiPush、OPPO/欢太、vivo、华为 HMS Push 6.12.0.300、荣耀、魅族、FCM/Firebase Messaging。
- **登录/分享**：微信（fluwx）、QQ（TencentKit，`tencent[已脱敏]`）、微博、Facebook、Google Sign-In、LINE、Twitter、Apple；国内运营商一键登录（`com.mobile.auth`、`com.cmic.sso`、阿里云号码认证 `libalicomphonenumberauthsdk_core.so`）。
- **支付**：支付宝 SDK（`com.alipay.sdk.*`）、微信支付（WXPayEntryActivity）、Google Play Billing 9.1.0。
- **统计/崩溃/日志**：神策 SensorsData 6.3.1、Sentry（Flutter + Android，带 DSN）、腾讯 Bugly、xcrash、阿里云 SLS Producer、SensorsData ContentProvider。
- **识别/语音/视觉**：讯飞 MSC（`libmsc.so`、`iss.openspeech.cn`）、Google MLKit barcode + Huawei ScanKit 2.12.0.301、OpenCV、百度 OCR（`com.baidu.ocr.ui.camera.CameraActivity`）、极验 GeeTest（`gt4.js`、`libgtc4core.so`、captcha id）。
- **基础组件**：AndroidX（Room/WorkManager/Startup/CameraX/WebKit/Security-Crypto）、Hilt/Dagger、OkHttp/Retrofit（`classes.dex` 字符串）、Glide、Picasso、EventBus、ZXing/JourneyApps、uCrop、PictureSelector、Blankj UtilCode、DCloud uni-app、Capacitor、FlutterBoost、PDF.js、BouncyCastle（由字符串推断）。

### 7.2 明文配置/密钥（已脱敏）

原 APK 的 Manifest / strings.xml 中还存在一批客户端标识与 SDK Key（Sentry DSN、Google API Key、Facebook Client Token、微信/QQ AppID、极验 Captcha ID，以及 JPush 与小米/OPPO/vivo/魅族推送的 AppKey/AppSecret 等）。出于公开仓库合规考虑，本仓库不转载这些具体数值；它们属于客户端公开标识，不等同于服务端密钥。

---

## 8. 本次产出的文件

| 文件 | 说明 |
|---|---|
| `jccloudprinter_6.7.4.apk` | 原始样本（174 MB，MD5 已校验） |
| `REPORT.md` | 本报告 |
| `apktool_out/` | apktool 2.11.1 反编译结果：完整 `AndroidManifest.xml`、`res/`、`smali/`（仅壳类）、`lib/`、assets |
| `jadx_out/` | jadx 1.5.1 反编译结果（仅壳类 `com/secneo/apkwrapper/*` + `R.java`） |
| `tools/jadx/`、`tools/apktool.jar` | 本次使用的反编译工具 |
| `libapp_strings.txt` | libapp.so 全部 ASCII 字符串（156,986 行） |
| `flutter_strings_report.txt` | 通道/API/加密关键词归类结果 |
| `dart_modules.txt` | Dart 包与页面源文件路径清单 |
| `api_paths.txt` | 142 条路径型接口 |
| `urls_full.txt` / `hosts.txt` | 全 APK URL（1,339 条）与主机聚合 |
| `manifest_summary.json` | Manifest 组件/权限/导出项/深链/meta-data 机读汇总 |
| `dex_classes.txt` | classes.dex 追加区中可读的 1,159 个业务类引用 |
| `elf_symbols.txt` | 原生库导出符号（libniimbot_canvas_image 的 JNI 入口等） |
| `scripts/*.py` | 上述抽取脚本（可复现） |

---

## 9. 复现命令

```powershell
# 1) 下载样本（应用宝 CDN 直链）
curl.exe -L -o jccloudprinter_6.7.4.apk "https://imtt.dd.qq.com/16891/apk/E796177B5F1F4BF410383B4A2188CA34.apk?fsname=com.gengcon.android.jccloudprinter.apk"
Get-FileHash .\jccloudprinter_6.7.4.apk -Algorithm MD5   # 期望 E796177B5F1F4BF410383B4A2188CA34

# 2) 资源与 Manifest
java -jar tools\apktool.jar d -f -o apktool_out jccloudprinter_6.7.4.apk

# 3) Java 反编译（本次只得到壳类）
java -Xmx8g -cp "tools\jadx\lib\*" jadx.cli.JadxCLI -d jadx_out --show-bad-code jccloudprinter_6.7.4.apk

# 4) Flutter/接口/清单抽取
python scripts\flutter_strings.py
python scripts\dart_modules.py
python scripts\extract_urls.py
python scripts\hosts.py
python scripts\manifest_summary.py
python scripts\dex_urls.py

# 5) 下一步动态解壳（需 root ARM 真机/模拟器，本次环境未连接设备）
pip install frida-tools frida-dexdump
frida-dexdump -U -f com.gengcon.android.jccloudprinter
java -Xmx8g -cp "tools\jadx\lib\*" jadx.cli.JadxCLI -d jadx_full dumps\
# Flutter 伪代码：blutter lib/arm64-v8a/libapp.so out_dir
```

---

## 10. 结论与后续重点

1. **加固只覆盖 Android DEX**：SecNeo/DexHelper 把真实 Kotlin/Java 代码 VMP 化（38 MB 追加区 + `libdexvmp.so`），但 `libapp.so` 未保护，源文件路径、类名、接口路径、拦截器名完整可读；静态分析应从 Flutter 侧切入。
2. **业务已大规模 Flutter 化**：C1、eTag、模板画布、打印设置、登录等核心流程都在 Dart 层，反编译 `libapp.so`（blutter）比死磕壳收益更高。
3. **网络层有签名/加密 + pinning**：`NiimbotHttpEncryptInterceptor` + `GraphQLDioEncryptionInterceptor` + `network_security_config` 双 pin；抓包需先绕过 pin 并处理请求加密（hook Dart/OkHttp 或直接读加密实现）。
4. **外部入口面**：`LaunchFromWebActivity`（任意 `niimbot://`）、`ExcelHookActivity`（外部文件）、`JCWebViewActivity`（外部 WebView）是后续动态测试前三个优先项。
5. **未完成项**：真实 DEX 内存 dump、Flutter 函数级反汇编、请求签名算法还原、蓝牙打印协议抓包（需要真机 + 打印机）。这些需要设备/模拟器才能推进。

---

## 11. 真机动态验证记录（2026-12-30，OnePlus 7T）

**设备**：`HD1900`（OnePlus 7T），Android 12 / SDK 31，arm64-v8a，`ro.build.type=user`，`ro.debuggable=0`，Bootloader 锁定（`verifiedbootstate=green`），无 `su`/Magisk；`adb root` 返回 `adbd cannot run as root in production builds`。

### 已完成

- `adb install -r jccloudprinter_6.7.4.apk` 成功；`am start -n com.gengcon.android.jccloudprinter/.LaunchActivity` 后进入 `melon.south.com.mainlibrary.v.MainActivity`（首页：行业模板、扫一扫、打印机连接、我的模板、场景案例；底部为 首页/应用/+/商城/我的）。进程：主进程（uid 10269）+ 独立 `:pushcore`（JPush）。
- 启动日志（`device_logcat_full.txt`）：
  - `com.niimbot.fastjson.JSONException: syntax error, expect {, actual pos 1, json : 8Rtv78RcafWQ...` —— 一段 Base64 形式的密文/数据被 fastjson 当 JSON 解析失败，说明壳/业务层存在自定义封装数据。
  - `Accessing hidden field ...InputMethodManager;->mCurRootView ... (blocked, reflection, denied)` —— 常规隐藏 API 反射限制，非致命。
  - Finsky 读取到应用首次安装与计费账户，Google Play Billing 通道已激活。
- **深链实测**（对照第 4 节）：
  - `adb shell am start -a android.intent.action.VIEW -d "niimbot://app/vip?popSku=1"` → `com.niimbot.viplibrary.VipActivity`，**未登录也能直接打开会员中心**（连续包月 ¥12 / 连续包年 ¥99 / 包月 ¥18 页面）。截图 `phone_deeplink_vip.png`。
  - `adb shell am start -a android.intent.action.VIEW -d "niimbot://app/home_scan"` → 回到 `MainActivity` 并弹出相机权限申请（文案：用于打印图片素材、条码识别、二维码识别、文字识别、设置自定义头像、用户反馈）。截图 `phone_deeplink_scan.png`。
  - 结论：`LaunchFromWebActivity` 的 `niimbot://` scheme 路由确实可由 adb/任意外部应用触发；路由分发与参数校验在加固 DEX 与 Flutter 内部，外部无法直接枚举。
- **原生网络栈线索**（logcat `System.err`）：
  - `melon.south.com.baselibrary.intercepter.TimeoutInterceptor.intercept(TimeoutInterceptor.kt:70)`
  - `so2.intercept(HeaderInterceptor.kt:313)`
  - `fl6.intercept(TestUrlInterceptor.kt:13)`
  - `okhttp3.internal.http.RealInterceptorChain.proceed(...)`
  - 说明原生层 OkHttp 拦截器顺序为「超时/测试环境/Header 注入」，混淆后的类名 `so2`、`fl6`；与 Flutter 侧 `NiimbotHttpEncryptInterceptor` 等形成两套网络栈。

### 非 root 限制（实测）

| 尝试 | 结果 |
|---|---|
| `run-as com.gengcon.android.jccloudprinter id` | `run-as: package not debuggable` |
| `am dumpheap <pid> /data/local/tmp/jc.hprof` | `SecurityException: Process not debuggable` |
| `head /proc/<pid>/maps` | `Permission denied`（`/proc/<pid>/status` 可读，`TracerPid: 0`） |
| `su -c id` | `su: inaccessible or not found` |
| `adb root` | `adbd cannot run as root in production builds` |

因此：**在当前未 root、未重打包的真机上，无法 dump 内存 DEX、无法 attach Frida/hook 进程**。设备端已完成能做的动态验证（安装、启动、日志、深链路由），继续解壳需要下列之一：

1. **解锁 Bootloader + Magisk**（OnePlus 7T 解锁会清空数据）：然后 `adb shell su`、推送 frida-server、`frida-dexdump` / Frida hook；
2. **带 root 的 ARM64 模拟器或云真机**（APK 只有 arm64-v8a / armeabi-v7a，x86_64 模拟器需 ARM 转译或直接跑不动加固库）；
3. **重打包注入 frida-gadget**：apktool 回编 + 注入 + 重签；但 SecNeo 的 `assets/meta-data/manifest.mf` + `rsa.sig` 完整性校验大概率检测到改动，不推荐作为第一步。

### 本次新增设备端产物

| 文件 | 说明 |
|---|---|
| `phone_app_1.png` | 安装后首页截图 |
| `phone_deeplink_vip.png` | `niimbot://app/vip?popSku=1` 打开的会员中心 |
| `phone_deeplink_scan.png` | `niimbot://app/home_scan` 触发的相机权限弹窗 |
| `device_logcat_full.txt` | 安装后全量 logcat |
| `device_info.txt` | 机型/版本/安装信息 |

---

## 12. 打印机控制协议（补充）

协议实现位于加固 DEX 内的 `com.gengcon.www.jcprintersdk`（`NiimbotSppPacket`、`DataCheck`、`DataGenerator`、`DataProcess`、`DataSend`、`HeartbeatThread`、`ProtocolV2PrinterTask`…`ProtocolV6PrinterTask`，以及各机型 `PrintTask/InfoGetter/InfoSetter`）。完整协议解析、帧格式、命令 ID 表、打印时序、位图/灰度/双色编码、状态与错误码、示例字节流见 **`PROTOCOL.md`**；可执行编解码器见 **`scripts/niimbot_proto.py`**。核心要点：标准帧 `55 55 | cmd | len | data | BCC(XOR) | AA AA`，Connect 需在帧前加 `03`，灰度行 `0x8D` 用 16 位长度帧，固件命令用 CRC32 帧；协议版本经 `Connect(0xC1)` + `PrinterStatusData(0xA5)` 协商，目标 SDK 覆盖到 V6（公开资料只到 V5）。

**Web 打印页面**：`web/printer.html`（使用说明 `web/README.md`）已实现 Web Bluetooth 直连 → 握手/版本协商 → 读能力 → 文本/一维码/二维码/图片排版 → 1-bit 点阵行发送的完整流程，可用来在 Chrome/Edge 里连接 NIIMBOT 打印机并自定义打印内容。

---

> 整理说明：本文件由原始本地分析报告脱敏整理而来。APK 二进制、反编译输出目录、APK 提取的原始文件（`manifest_summary.json`、`libapp_strings.txt`、`dex_classes.txt` 等，可能含客户端标识）均未随本仓库公开；仓库只保留分析结论与可复用的协议/网页代码。
