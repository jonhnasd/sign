---
tags: [项目, ESP32, HID, TinyUSB, Android, 绝对坐标, 手机自动化]
type: 项目
created: 2026-11-30
updated: 2026-11-30
owner: 秋雨
status: active
execution: read_only
verified_at: 2026-11-30
review_by: 2027-05-30
---

# 项目：ESP32-S3 绝对坐标 HID 触摸固件（WiFi 收指令 + USB 控手机）

## 🚀 快速开始

> [!note] 一句话方案
> ESP32-S3 用 **WiFi 收 HTTP 指令**、用 **USB 模拟 HID 触摸屏 + 键盘** 输出。
> 电脑/手机浏览器发 `/tap`/`/swipe`/`/key` → ESP32 通过 USB-OTG 把触摸事件送进安卓手机。
> 与 [[项目-手机调试能力链]] 的 ADB/FIRERPA 是**两条独立路线**：HID 路线不需 root、不需 ADB 调试开关，手机把它当真触摸；ADB 路线能力更强但要授权。

### 前置条件
- ESP32-S3 Native USB 接电脑（烧录/调试）或手机 OTG（实际控制）
- PlatformIO 6.2.0（Python311 `-m platformio`）+ esptool v5.7.0（WorkBuddy 独立环境）
- 烧录时用户按住 BOOT 键（软件复位进不了 download mode）
- 电脑与 ESP32 同网段：连 `ESP32-HID-Setup`（`192.168.4.1`）或同网段 ZTE

### 一键入口
```bash
cd D:/Favorites/2026-11-29-19-06-53/esp32_hid
PY="C:/Users/Administrator/AppData/Local/Programs/Python/Python311/python.exe"
ESP="C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
FW="C:/Users/Administrator/.platformio/packages/framework-arduinoespressif32"
# ① 编译
"$PY" -m platformio run
# ② 烧录（按住 BOOT）
"$ESP" -m esptool --port COM4 --before default-reset --after no-reset write-flash \
  0x0 .pio/build/esp32s3_hid/bootloader.bin \
  0x8000 .pio/build/esp32s3_hid/partitions.bin \
  0xe000 "$FW/tools/partitions/boot_app0.bin" \
  0x10000 .pio/build/esp32s3_hid/firmware.bin
# ③ 松开 BOOT 冷启动 → 查状态
"$PY" -c "import urllib.request; print(urllib.request.urlopen('http://192.168.4.1/data',timeout=5).read().decode())"
```

### 预期输出
```
Hash of data verified.          ← 烧录成功
{"connected":false,"ip":"192.168.4.1","mode":"AP",
 "hidReady":true,"usbBool":true,"tudConn":true,"tudMount":true,...}
```
PnP 出现「符合 HID 标准的触摸屏」+「HID Keyboard Device」= 成功。

**硬件**：ESP32-S3（16MB Quad Flash / 8MB PSRAM / Native USB），MAC `44:BD:8D:71:9E:E4`，COM4。
**工程目录**：`D:/Favorites/2026-11-29-19-06-53/esp32_hid/`
**原厂固件备份**：`backup/esp32s3_full_16MB_20261130_094421.bin`（16MB 全量）

---

## 🧭 架构（别再搞混两条通道）

```
电脑(发指令) --WiFi--> ESP32 --USB-OTG线--> 手机(被触摸)
                         ↑
              WiFi 只传指令，USB 才是控制通道
```

| 连接 | 作用 | 谁连谁 |
|---|---|---|
| WiFi | 把 HTTP 指令送进 ESP32 | 电脑 ←→ ESP32 |
| USB 线 | 把触摸/按键送进手机 | ESP32 → 手机 |

🔴 **最容易犯的错**：以为「手机连上 ESP32 的 WiFi / 连上 ZTE」就能控制手机。**不能。** 被控端取决于 USB 线插在哪。手机连 WiFi 只是进局域网，不产生任何控制。USB 插电脑就点电脑，插手机才点手机。

---

## ✅ 已跑通的状态（2026-11-30）

| 项目 | 状态 |
|---|---|
| 绝对坐标 Digitizer HID 描述符 | ✅ 手指/尖端开关 + 16bit X,Y（Logical Max 32767） |
| 开机自动枚举 HID | ✅ 修复版固化 `USB.begin()` 进 `setup()`，冷启动即出触摸屏+键盘，无需访问 `/data` 激活 |
| HTTP API | ✅ `/data /tap /swipe /key /text /wifi /dfu /reboot` |
| 坐标映射 | ✅ 屏幕 1272×2800 → 32767 归一化 |
| WiFi 配网 | ✅ NVS `hidcfg`/`ssid`+`pass`；已连过 `ZTE_43AF48`（STA IP `192.168.0.103`），连不上时 fallback 回 AP `ESP32-HID-Setup`（`192.168.4.1`） |
| 免按键刷机 | ✅ HTTP `/dfu` 触发（但**仅重启，进不了 download mode**，见下） |
| 手机真机触摸 | ⏳ 待验证（USB 插手机 OTG 后跑 `phone_test.py full`） |

---

## 🔧 关键技术点（都是踩坑换来的）

### 1. HID 注册时序铁律：`addDevice()` 必须在构造函数里

框架 `USBHID.cpp` 的 `tinyusb_enable_hid_device()` 开头：
```cpp
if (tinyusb_hid_is_initialized) {
  log_e("TinyUSB HID has already started! Device not enabled");
  return false;
}
```
`tinyusb_hid_is_initialized` 在 `USB.begin()` 构建描述符时置位。所以 `addDevice()` 必须在 **`USB.begin()` 之前**调用。

- ✅ 正确：放进 `USBTouch` / `USBHIDKeyboard` 的**构造函数**（全局静态初始化，早于 `app_main()`）。官方范例 `CustomHIDDevice.ino` 就这么做。
- ❌ 错误：放在 `setup()` 里 → 已被 `USB.begin()` 抢先 → 注册被拒 → HID 永不枚举。
- `hid.begin()` 仍要在 `setup()` 调（建信号量），否则 `SendReport` 报 `TX Semaphore is NULL`。

### 2. `setup()` 必须显式调 `USB.begin()`（本项目的致命坑）

Arduino core 3.x 的 `app_main()` 里：
```cpp
#if ARDUINO_USB_ON_BOOT && !ARDUINO_USB_MODE
  USB.begin();
#endif
```
而 `ARDUINO_USB_ON_BOOT = CDC_ON_BOOT | MSC_ON_BOOT | DFU_ON_BOOT`。

**本项目配 `ARDUINO_USB_MODE=0` + `CDC_ON_BOOT=0` + `DFU_ON_BOOT=0`（纯 HID 模式）→ `ARDUINO_USB_ON_BOOT=0` → `app_main()` 不调 `USB.begin()`**。若 `setup()` 也不调，TinyUSB 从头到尾没初始化，USB 停在 ROM 的 USB-Serial-JTAG，HID 永不枚举。

- 症状：`/data` 里 `usbBegin:true` 但 `usbBool:false`、`hidReady:false`（`usbBegin` 是被动访问 `/data` 时才触发的假象）。
- 修复：`setup()` 开头显式 `USB.begin();`（幂等，重复调无害）。已固化进 16:13 修复版。

### 3. 🔴 `PID_1001` 不是「卡在 download mode」的判据（绕了几轮的元坑）

- `USB\VID_303A&PID_1001&MI_00`(COM4) + `&MI_02`(JTAG) **既可能是 ROM download mode，也可能是应用正常跑 HW-CDC**。
- 这块板 **TinyUSB 接管后 PID 仍是 1001**（不是框架里的 `PID_0002`）。所以 **PID 判据完全失效**。
- ✅ 可靠判据：**HTTP `/` 返回 200**（app 在跑）+ `/data` 的 `hidReady`/`usbBool`/`tudMount`。
- ❌ 不可靠：PnP 的 PID、`netsh wlan show networks` 的扫描缓存（会显示上次结果，假「热点还在」）。强制扫描用 `mode=bssid`。

### 4. pyserial 的 DTR/RTS 会误触发复位

ESP32-S3 的 USB-Serial-JTAG 把 DTR 映射 GPIO0(BOOT)、RTS 映射 EN。pyserial 默认 `dtr=True/rts=True` → 一开串口就拉低 GPIO0 → 复位进 download mode。
- 打开 COM4 前必须 `dtr=False, rts=False`。
- `esptool --before default-reset` 会主动进 download mode（能连上）；`--before no-reset` 要求芯片**已在** download mode，否则探针全程无效（上一轮「复位无效」全是这个伪结论）。

### 5. 软件复位进不了 download mode → 烧录用按住 BOOT

`/dfu` 端点用 `pinMode(0,OUTPUT); digitalWrite(0,LOW); ESP.restart()`，但 **ESP.restart() 会让 GPIO0 恢复高电平**，进不了 download mode（实测 30s COM4 不变串口）。
`esptool run` / `hard-reset` / `watchdog-reset` 全试过，在此板上都不触发真实重枚举。

✅ **可靠烧录法**：
1. 用户**按住 BOOT 键**
2. esptool `--before default-reset`（DTR 拉低 IO0 进 download mode）
3. 烧完**松开 BOOT** → 冷启动即跑新固件

```bash
FW="C:/Users/Administrator/.platformio/packages/framework-arduinoespressif32"
PY="C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
"$PY" -m esptool --port COM4 --before default-reset --after no-reset write-flash \
  0x0        .pio/build/esp32s3_hid/bootloader.bin \
  0x8000     .pio/build/esp32s3_hid/partitions.bin \
  0xe000     "$FW/tools/partitions/boot_app0.bin" \
  0x10000    .pio/build/esp32s3_hid/firmware.bin
```

### 6. 烧录偏移与 otadata

- PlatformIO `espressif32@8.0.0` + `board=esp32-s3-devkitc-1`，分区表 `default_16MB.csv`（**纯 OTA，无 factory 分区**）。
- **必须**烧 `boot_app0.bin` 到 `0xe000`（框架路径 `tools/partitions/boot_app0.bin`，PlatformIO 不生成它），否则 bootloader 找不到可启动 app。
- 分区：app0@`0x10000` + app1@`0x650000` 各 6MB → **支持双固件并存 + OTA 切换**（改 otadata 指向 app0/app1）。
- eFuse 干净：Secure Boot Disabled / Flash Encryption Disabled，不干扰启动。

### 7. 工具链

- PlatformIO CLI 不在 PATH，各解释器 `import platformio` 缺失 → 用 `C:/Users/Administrator/AppData/Local/Programs/Python/Python311/python.exe -m pip install platformio`（装了 6.2.0），编译 `-m platformio run`。
- esptool 在 WorkBuddy 独立环境：`C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe -m esptool`（v5.7.0）。
- Windows `netsh wlan show profile ... key=clear` 输出是 **GBK**，Python 读取要 `.decode('gbk')`；密码字段叫「关键内容」。

---

## 📡 HTTP API

| 端点 | 作用 |
|---|---|
| `/data` | 状态 JSON：`connected/ip/mode/ssid/hidReady/usbBool/tudConn/tudMount/tudSusp/x/y` |
| `/tap?x=&y=` | 绝对坐标点击（坐标范围 1272×2800 → 32767） |
| `/swipe?x1=&y1=&x2=&y2=` | 滑动 |
| `/key?k=home` | 按键（home/back/esc/方向键等） |
| `/text?s=` | 输入文本 |
| `/wifi?s=SSID&p=密码` | 配网，存 NVS 后重启 |
| `/dfu` | 重启（**仅重启，非进 download mode**） |
| `/reboot` | 重启 |

## 🧪 手机控制流程（USB 插手机后）

1. 手机开 OTG 功能（部分 ROM 10 分钟自动关），用 OTG 转接头接 ESP32 USB。
2. 电脑上 ESP32 的 HID 设备消失 = 切换成功；WiFi 连 `ESP32-HID-Setup`（或同网段的 ZTE）访问 `192.168.4.1`。
3. 修复版开机已自动枚举，无需激活；跑 `phone_test.py full`（**工作区脚本，位于 `D:/Favorites/2026-11-29-19-06-53/esp32_hid/phone_test.py`，不在库脚本索引内**）：`status/activate/home/tap/swipe/full`。
4. 先发 HOME 键（Android 100% 支持，回桌面即证明通道打通），再测 tap/swipe（部分 ROM 可能不支持 HID 触摸屏）。

`phone_test.py`（工作区脚本，**已失效于库脚本索引**——它只在 `D:/Favorites/2026-11-29-19-06-53/esp32_hid/` 工作区，不在库脚本索引登记范围）的 BASE 当前指向 `192.168.4.1`（AP 模式）；若 ESP32 连上 ZTE 需改成 `192.168.0.103`。

---

## 📌 关联

- [[项目-手机调试能力链]] —— ADB/FIRERPA/MCP 路线（本项目的对照方案）
- [[项目-手机接入工具链]] —— 通用手机接入
- [[经验-踩坑手册]] —— pyserial DTR/RTS、netsh GBK 等通用坑的正文出处

## 更新日志

- `2026-11-30` — 建库。记录完整方案、7 个关键技术点、HTTP API、手机控制流程；HID 枚举 + 持久化烧录均验证通过。
