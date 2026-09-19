# STM32 Bootloader Project

> Custom UART bootloader + PyQt5 flasher for **STM32F401CC** (Cortex-M4, 256 KB Flash / 64 KB RAM). PlatformIO + CMSIS, STM32 HW CRC, 4-phase flash pipeline.

<p align="center">
  <img src="docs/screenshots/gui_main.png" width="85%" alt="STM32 Bootloader Flash Tool — Main Window"/>
  <br/>
  <em>STM32 Bootloader Flash Tool — idle, connected, and flashing states (real screenshots from the tool)</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/MCU-STM32F401CC-03234B?style=flat-square&logo=stmicroelectronics" alt="MCU"/>
  <img src="https://img.shields.io/badge/Framework-CMSIS-00979D?style=flat-square" alt="CMSIS"/>
  <img src="https://img.shields.io/badge/Build-PlatformIO-FF6600?style=flat-square" alt="PlatformIO"/>
  <img src="https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt" alt="PyQt5"/>
  <img src="https://img.shields.io/badge/Protocol-UART%20115200%208N1-38bdf8?style=flat-square" alt="UART"/>
  <img src="https://img.shields.io/badge/CRC-STM32%20HW-22c55e?style=flat-square" alt="CRC"/>
</p>

---

## Table of Contents

- [Overview](#overview)
- [Screenshots](#screenshots)
- [System Architecture](#system-architecture)
- [Memory Map](#memory-map)
- [Communication Protocol](#communication-protocol)
- [Boot Flow](#boot-flow)
- [Bootloader & Application Handover Flows](#bootloader--application-handover-flows)
  - [1. Bootloader Power-On Flow](#1-bootloader-power-on-flow)
  - [2. Bootloader → Application Jump](#2-bootloader--application-jump-bootloader-jumps-to-app)
  - [3. Application → Bootloader Jump (for Update)](#3-application--bootloader-jump-app-requests-update)
- [Project Structure](#project-structure)
- [Hardware Setup](#hardware-setup)
- [How to Run](#how-to-run)
  - [1. Flash the Bootloader (ST-Link)](#1-flash-the-bootloader-st-link)
  - [2. Flash the Application (Bootloader + GUI)](#2-flash-the-application-bootloader--gui)
  - [3. Python GUI — Install & Run](#3-python-gui--install--run)
  - [4. CLI / Debug Script](#4-cli--debug-script)
- [GUI Usage Guide](#gui-usage-guide)
- [Firmware Build](#firmware-build)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Overview

Two-stage system:

| Part | Location | Purpose |
|------|----------|---------|
| **Bootloader** | `0x08000000` — 32 KB (Sectors 0-1) | Power-on decision, UART command handler, Flash/Crc drivers, jump to app |
| **Application** | `0x0800C000` — 208 KB (Sectors 3-5) + Meta @ `0x08008000` | User firmware (demo `LedApp` + `bootloader_interface` for `0xB0` enter-bootloader) |
| **Flasher GUI** | Host PC (PyQt5) | Erase / Write / Verify / Activate via UART, parses `.bin` / `.hex` / `.elf` |

**Key features:**

- ✅ Custom linker scripts — bootloader 32 K, `APP_META` 16 K at `0x08008000` (`__app_meta_start`), app 208 K
- ✅ Metadata validation — `AppInfo` (`magic 0xDEADBEEF`, `appStartAddress`, `appSize`, `usedSectors`) at offset `0x194`
- ✅ RAM marker `0x2000FFFC` (`0x11223344` = stay in bootloader) — app can request `System_Reset()` into BL via `0xB0`
- ✅ Robust UART protocol — `SOF 0xAA`, `CMD`, `LEN BE`, `DATA`, `CRC32 BE` (STM32 HW compatible, LE word packing, poly `0x04C11DB7`)
- ✅ 4-phase pipeline — `Erase → Write (252 B chunks) → Verify → Activate` with progress + cancellable `QThread`
- ✅ Safety checks — bootloader sectors 0-1 brick warnings, mass-erase double confirm, sector bitmap, CRC on every packet

---

## Screenshots

All screenshots are **real** — captured via `window.grab()` on `DISPLAY=:0` (`python_gui/venv/bin/python /tmp/take_many_screenshots.py`) — no mockups.

> **Board NOT connected** — `23 steps` below are simulated with `set_connected(True)` / `set_firmware_info()` so every button/panel is visible without hardware. Log messages show `simulated — no board` where applicable.

### Quick Overview (4 states)

| Idle — disconnected | File loaded — Binary @ `0x08008000`, sectors 2-3 |
|---|---|
| <img src="docs/screenshots/gui_main.png" width="100%" alt="Idle"/> | <img src="docs/screenshots/gui_file_loaded.png" width="100%" alt="File loaded"/> |

| Flashing — 45%, writing chunk `0x08009800` | Complete — version `2.1.3`, chip `0x0433`, 100% |
|---|---|
| <img src="docs/screenshots/gui_flashing.png" width="100%" alt="Flashing"/> | <img src="docs/screenshots/gui_complete.png" width="100%" alt="Complete"/> |

### Step-by-Step — Every Button & Section (board not connected)

#### 1) Connection

| 01 — Disconnected, controls disabled | 02 — Connected (simulated), enabled |
|---|---|
| <img src="docs/screenshots/steps/01_disconnected_idle.png" width="100%" alt="01 disconnected"/> | <img src="docs/screenshots/steps/02_connected_simulated.png" width="100%" alt="02 connected"/> |

*`ConnectionPanel:24` — Port `/dev/ttyUSB0` + Baud `115200` + Refresh/Connect/Disconnect. Disconnected disables all operations (`set_controls_enabled(False)`); simulated connect enables them.*

#### 2) Device Information

| 03 — Get Version `2.1.3` | 04 — Get Chip ID `0x0433` |
|---|---|
| <img src="docs/screenshots/steps/03_device_info_get_version.png" width="100%" alt="03 version"/> | <img src="docs/screenshots/steps/04_device_info_get_chip_id.png" width="100%" alt="04 chip"/> |

*Buttons `🔍 Get Version` (`0x01`) / `🔍 Get Chip ID` (`0x02`) — labels turn from `--` to values; log shows `✓ ... AA 79 ... [CRC]`.*

#### 3) Erase

| 05 — Erase Sector 2 (App, green safe) | 06 — Erase Sector 0 (Bootloader, red warning) |
|---|---|
| <img src="docs/screenshots/steps/05_erase_sector_app_safe.png" width="100%" alt="05 app safe"/> | <img src="docs/screenshots/steps/06_erase_sector_bootloader_warning.png" width="100%" alt="06 warning"/> |

| 07 — Mass Erase unchecked (disabled) | 08 — Mass Erase checked (enabled) |
|---|---|
| <img src="docs/screenshots/steps/07_mass_erase_unchecked.png" width="100%" alt="07 unchecked"/> | <img src="docs/screenshots/steps/08_mass_erase_checked.png" width="100%" alt="08 checked"/> |

*`Erase Sector` combo lists `Sector 0-5: 0x0800XXXX [Bootloader/Application]` — `_on_sector_changed` shows green `ℹ️ Application` vs red `⚠️ Bootloader`. `Mass Erase` needs ☑ + double confirm, `60s` timeout (`0x44`).*

#### 4) Flash Firmware

| 09 — No file | 10 — Binary + Base Address `0x08008000` |
|---|---|
| <img src="docs/screenshots/steps/09_flash_no_file.png" width="100%" alt="09 no file"/> | <img src="docs/screenshots/steps/10_flash_binary_loaded.png" width="100%" alt="10 bin"/> |

| 11 — Intel HEX, 2 segments, sectors 2-4 | 12 — ELF, entry `0x08008999` |
|---|---|
| <img src="docs/screenshots/steps/11_flash_hex_loaded.png" width="100%" alt="11 hex"/> | <img src="docs/screenshots/steps/12_flash_elf_loaded.png" width="100%" alt="12 elf"/> |

| 13 — Options all ☑ (Verify/Auto-erase/Auto-activate) |
|---|
| <img src="docs/screenshots/steps/13_flash_options_all_checked.png" width="100%" alt="13 options"/> |

*`Browse…` → `ParserFactory.parse_file` → shows File Name/Type/Raw Size/Start/End/Entry/Segments/Sectors + `QTextEdit` sector map. `.bin` shows Base Address row (`_set_base_address_visible(True)`), `.hex`/`.elf` hide it.*

#### 5) Flash Progress — 4 Phases

| 14 — Phase 1 Erase 15% | 15 — Phase 2 Write 45% |
|---|---|
| <img src="docs/screenshots/steps/14_flash_progress_erase.png" width="100%" alt="14 erase"/> | <img src="docs/screenshots/steps/15_flash_progress_write.png" width="100%" alt="15 write"/> |

| 16 — Phase 3 Verify 75% | 17 — Phase 4 Activate 92% |
|---|---|
| <img src="docs/screenshots/steps/16_flash_progress_verify.png" width="100%" alt="16 verify"/> | <img src="docs/screenshots/steps/17_flash_progress_activate.png" width="100%" alt="17 activate"/> |

| 18 — Complete 100% |
|---|
| <img src="docs/screenshots/steps/18_flash_complete.png" width="100%" alt="18 complete"/> |

*`FlashWorker` (`main_window.py:44`) — `Erase (30s)` → `Write 252B chunks (0x21)` → `Verify read-back (0x11)` → `Activate 0x65 [size|addr|sectors]` — progress bar + log `→ Chunk #27: 0x08009800, 252 B`.*

#### 6) Read / Jump / Bootloader

| 19 — Read Memory `256 B @ 0x08008000` | 20 — Jump to Application `0x08008000` |
|---|---|
| <img src="docs/screenshots/steps/19_read_memory.png" width="100%" alt="19 read"/> | <img src="docs/screenshots/steps/20_jump_to_app.png" width="100%" alt="20 jump"/> |

| 21 — Enter Bootloader Mode `0xB0` |
|---|
| <img src="docs/screenshots/steps/21_enter_bootloader.png" width="100%" alt="21 bootloader"/> |

*`Read Memory` (`0x11` `[addr 4B|len 2B]`) dumps hex+ASCII; `Jump` (`0x51` `allow_partial`) resets; `Enter Bootloader` (`AppCommandsHandler:40` `0xB0`) writes `0x11223344 @ 0x2000FFFC` then `System_Reset`.*

#### 7) Log & Overview

| 22 — Error: timeout when board not connected | 23 — Overview (all populated) |
|---|---|
| <img src="docs/screenshots/steps/22_log_error_timeout.png" width="100%" alt="22 error"/> | <img src="docs/screenshots/steps/23_overview_all_populated.png" width="100%" alt="23 overview"/> |

*Right `LogPanel:45` — timestamped, color `info/success/warning/error`, `Clear/Save`; `22` shows `✗ Failed to get version — TIMEOUT ... Sent AA 01 ...` — expected without board.*

---

## System Architecture

![System Architecture](docs/images/architecture.svg)

**Host:** `python_gui/main.py:17` → `gui/main_window.py:268` (`QMainWindow`, `QSplitter`, `FlashWorker`) → `bootloader/uart_handler.py:32` + `parsers/` (`FirmwareImage`, `MemorySegment`).
**Target:** `firmware/bootloader/src/main.c:19` → `bootloader.c:97` (`Bootloader_Init` → `Bootloader_Start` infinite loop, IRQ `Bootloader_vdRXCallback:129`) → `MCAL` (`FLASH`, `CRC`, `UART`, `RCC`, `GPIO`) + `HAL` (`HSERIAL`, `MCU`).

---

## Memory Map

![Memory Map](docs/images/memory_map.svg)

| Region | Address | Size | Sectors | Content |
|--------|---------|------|---------|---------|
| **Bootloader** | `0x08000000`–`0x08007FFF` | 32 KB | 0 (16 K) + 1 (16 K) | `.isr_vector`, `.text`, `.rodata` |
| **APP_META** | `0x08008000`–`0x0800BFFF` | 16 KB | 2 (16 K) | `AppInfo` (`__app_meta_start`), written by `ACTIVATE 0x65` |
| **Application** | `0x0800C000`–`0x0803FFFF` | 208 KB | 3 (16 K) + 4 (64 K) + 5 (128 K) | `LedApp`, `HSERIAL`, app code |
| **RAM** | `0x20000000`–`0x2000FFFB` | 64 K-4 | — | `.data`, `.bss`, heap 512 B, stack 1024 B |
| **Marker** | `0x2000FFFC` | 4 B | — | `BOOTLOADER_MARKER` — `0x11223344` = stay in BL |

Boot decision `main.c:24`:
```c
if (magic==0xDEADBEEF && appStartAddress==(uint32_t)appInfo && appSize>0 && *marker!=0x11223344)
    { SetSP(*(app+0)); Jump(*(app+4)); }
*marker = 0; Bootloader_Init(); Bootloader_Start();
```

---

## Communication Protocol

![Protocol](docs/images/protocol.svg)

**Packet format** `python_gui/bootloader/protocol.py:4` and `firmware/bootloader/src/APP/bootloader.c:14`:

```
Request  (Host → MCU): [ SOF 0xAA (1B) | CMD (1B) | LEN BE (2B) | DATA 0-256B | CRC32 BE (4B) ]  total 8-264 B
Response (MCU → Host): [ SOF 0xAA (1B) | ACK 0x79 / NACK 0x1F (1B) | LEN BE (2B) | ERR+PAYLOAD | CRC32 BE (4B) ]
CRC covers [SOF|CMD|LEN|DATA] — STM32 HW: LE word packing, pad 0xFF to 4B, poly 0x04C11DB7, init 0xFFFFFFFF — see protocol.py:96
```

**Command set:**

| CMD | Name | Payload → Response | Timeout | Handler |
|-----|------|-------------------|---------|---------|
| `0x01` | `GET_VERSION` | — → `[MAJ,MIN,PATCH]` (`2.1.3`) | 1.0 s | `Process_GetVersion_Command` |
| `0x02` | `GET_CHIP_ID` | — → `[ID_H,ID_L]` (`0x0433` = F401) | 1.0 s | — |
| `0x43` | `ERASE_SECTOR` | `[sector 0-5]` → `ACK` | 30 s | `Process_EraseSector_Command` |
| `0x44` | `MASS_ERASE` | — → `ACK` | 60 s | `Process_MassErase_Command` |
| `0x11` | `READ_MEMORY` | `[addr BE 4B | len BE 2B]` → `[ERR|data]` | 2.0 s | `Process_ReadMemory_Command` |
| `0x21` | `WRITE_MEMORY` | `[addr BE 4B | data]` → `ACK` | 2.0 s | `Process_WriteMemory_Command` |
| `0x51` | `JUMP_TO_APP` | `[addr BE 4B]` → `ACK` then `System_Reset` | 2.0 s | `Process_JumpToAddress_Command` |
| `0x65` | `ACTIVATE_APP` | `[size 4B | addr 4B | sectors 1B]` → `ACK` | 2.0 s | `Process_ActivateApplication_Command` |
| `0xB0` | `ENTER_BOOTLOADER` | *(app only, via `app_commands.py:26`)* | 3.0 s | `bootloader_interface.c` |

**Example** — write 4 B at `0x08008000`:
```
TX: AA 21 00 08 08 00 80 00 DE AD BE EF [CRC BE]   // SOF|WRITE|LEN8|addr+data|CRC
RX: AA 79 00 01 00 [CRC]                           // ACK + ERR_OK
RX: AA 1F 00 01 03 [CRC]                           // NACK ERR_CRC (0x03)
```

Error codes `protocol.py:58`: `0x00 OK`, `0x01 UNKNOWN_CMD`, `0x02 INVALID_LENGTH`, `0x03 CRC`, `0x0B INVALID_SECTOR`, `0x0C SEQUENCE`, …

---

## Boot Flow

![Boot Flow](docs/images/boot_flow.svg)

1. **Power-on** → `main.c` reads `AppInfo` at `__app_meta_start` (`0x08008000`)
2. **Decision** → valid `magic+addr+size` and no marker → `SetSP` + jump; otherwise `Bootloader_Start()`
3. **BL loop** → `WAIT_FOR_HEADER` (4 B) → `WAIT_FOR_PAYLOAD` (LEN+CRC) → `CheckCrc()` → `Process_*` → `SendAck/Nack`
4. **FlashWorker** (GUI) → `Erase (15%)` → `Write 252 B chunks (60%)` → `Verify read-back (85%)` → `Activate 0x65 (100%)`
5. **Activate** writes `DEADBEEF` + metadata to `APP_META`; next boot jumps to `0x08008000`.
6. **App → BL** — GUI sends `0xB0`, app writes `0x11223344` to `0x2000FFFC` + `System_Reset()`, BL clears marker and stays active.

---

## Bootloader & Application Handover Flows

> **How does the device decide where to run? No BOOT0 button — everything is via Flash metadata + RAM marker + UART commands.**
>
> The diagram below visualizes the three handover paths that make field updates work without ST-Link. Each column corresponds to one flow — follow arrows top→bottom.

![Handover Flows — Power-On, Bootloader→App, App→Bootloader](docs/images/handover.svg)

### 1. Bootloader Power-On Flow

**Files:** `firmware/bootloader/src/main.c:57` | `firmware/bootloader/include/APP/bootloader.h:22` | `firmware/bootloader/CustomLinkerScript.ld:38`

*Every reset (power-on, `System_Reset()`, debugger) lands in `Reset_Handler` → `main()`.*
See **column 1 (blue)** in the SVG.

- **Read** `AppInfo` at `__app_meta_start` (`0x08008000`, Sector 2) — `reserved[0x194]` + `magic` + `addr` + `size` + `sectors`.
- **Validate** 4 conditions in `main.c:75`:
  - `magic == 0xDEADBEEF` (written by `ACTIVATE 0x65` — erased Flash is `0xFFFFFFFF` → fails → stays in BL)
  - `appStartAddress == (uint32_t)appInfo` (self-consistent — detects corruption)
  - `appSize > 0`
  - `*0x2000FFFC != 0x11223344` (RAM marker — see App→BL flow)
- **Result table:**

| Condition fails → why? | Result |
|---|---|
| `magic != DEADBEEF` (first flash) | Stay in BL — host must flash via GUI |
| `addr != self` | Stay in BL — safety |
| `size == 0` | Stay in BL |
| `marker == 0x11223344` (app requested update) | **Stay in BL even though app valid** |
| All pass | **Jump to app** (column 2) |

- If **NO** → `*0x2000FFFC = 0`, `Bootloader_Init()` (MCU clocks + HSERIAL `UART2 @115200` + CRC) → `Bootloader_Start()` never returns — loops in `Bootloader_vdRXCallback()` (`bootloader.c:129`): `WAIT_FOR_HEADER 4B` → `WAIT_FOR_PAYLOAD LEN+CRC` → `CheckCrc` → `Process_*` → `SendAck/Nack` → re-arm.
- *Fresh chip naturally stays in BL because erased Flash ≠ `DEADBEEF` — no button needed; after `ACTIVATE` next reset auto-jumps.*

### 2. Bootloader → Application Jump (Bootloader Jumps to App)

**Files:** `firmware/bootloader/src/main.c:75` | `firmware/bootloader/src/MCAL/util.c:5` | `firmware/bootloader/src/APP/bootloader.c:471` (`0x51`)

*The normal “run the app” path when `AppInfo` is valid and no marker — plus host-forced jump.*
See **column 2 (green)** in the SVG.

- **Activation prerequisite** — host must have sent `ACTIVATE 0x65` (`bootloader.c:527`): `TX [size BE 4B | addr BE 4B | sectors 1B]` → `Flash_ProgramWord(magic=DEADBEEF)`, `addr`, `size`, `sectors bitmap`. Without this, jump never happens even though code is in Flash.
- **Automatic jump** (no host):
  - `MSP = *(0x08008000)` — app’s initial stack (e.g. `0x20010000`, from app linker `_estack`) via `SetSP()` → `__set_MSP()` (`util.c:5`)
  - `Handler = *(0x08008004)` — app’s `Reset_Handler` (`startup_stm32f401xc.s`)
  - Branch to handler → `SystemInit` → app `main()` — bootloader abandoned until next reset.

| **Why `SetSP` is mandatory:** | App vector table word-0 is its stack. Without `SetSP`, app would run on bootloader’s stack → stack collision → hard fault. |

- **Host-initiated jump** (GUI `🚀 Jump to Application`):
  - GUI `jump_to_app(0x08008000)` → `[0xAA|0x51|0x0004|0x08008000|CRC]` → `Process_JumpToAddress_Command()` → erase `Sector 2`, write address to `&__app_meta_start`, `SendAck`, `wait_busy`, `System_Reset()` → next boot follows automatic path.
- *SVG shows vector table layout (word 0 MSP, word 1 handler) and `0x51` alternative.*

### 3. Application → Bootloader Jump (App Requests Update)

**Files:** `firmware/application/src/APP/bootloader_interface.c:1` | `firmware/application/src/main.c:6` | `python_gui/bootloader/app_commands.py:26` | `firmware/bootloader/src/main.c:11`

*How field updates work without BOOT0 — UART is owned by app, so app must voluntarily reset into BL.*
See **column 3 (amber)** in the SVG.

- **App setup** — `main.c:6`:
  - `initializeLEDApp()` (MCU+LED)
  - `Bootloader_Interface_init()` — arms `HSERIAL` async RX, `state=WAIT_FOR_HEADER` — listens for `0xB0` while `runLEDApp()` blinks forever (IRQ-driven, no blocking).
  - Without this, `0xB0` times out `3.0s` (`22_log_error_timeout.png`).

- **Full chain (4 steps, SVG right column):**
  - **① Host** GUI `🔄 Enter Bootloader Mode` → `AppCommandsHandler.enter_bootloader()` (`app_commands.py:206`) → `TX [0xAA|0xB0|0x0000|CRC] 8B`, `3.0s` timeout, waits `ACK`.
  - **② App** RX IRQ (`bootloader_interface.c:68`):
    - `WAIT_FOR_HEADER` → `0xAA` valid → `ProcessHeader()` → RX `4B CRC`
    - `WAIT_FOR_PAYLOAD` → `CMD==0xB0` → `Process_EnterBootloader_Command()` → `size==0`? else `NACK 0x02` → `CheckCrc` else `NACK 0x03` → `*(0x2000FFFC)=0x11223344` (RAM marker, last 4B of 64KB) → `SendAck [0xAA|0x79|0x0001|0x00|CRC]` → `wait_busy(1M)` (~10 ms) → `System_Reset()` (`SCB->AIRCR 0x05FA0004`).
  - **③ MCU resets** → bootloader `main.c:57` sees `*marker==0x11223344` → **no jump** (`if (... && *marker != ...) → false`) → `*marker=0` (clear for next normal boot) → `Bootloader_Init()` → `Start()` — now listening.
  - **④ Host** gets `ACK SUCCESS` (`main_window.py:829`), reconnects (USB-TTL may re-enumerate) → flashes new firmware via same session: `Erase → Write 252B chunks → Verify → Activate 0x65` → reset → new app runs.

- **Properties:**
  - Marker is **SRAM**, not Flash — survives `System_Reset()` but not power-off (intentional — power-off → normal jump).
  - `wait_busy(1M)` ensures ACK leaves UART before reset; GUI `allow_partial` (`app_commands.py:175`) treats partial `0xAA` as success if reset is fast.
  - **Soft vs hard entry:** `0xB0` is *soft* (needs cooperating app). If app frozen, use **ST-Link** `pio run -d firmware/bootloader -t upload` — hard recovery bypasses all checks.

- **End-to-end demo:**
  - *Board blinks `LedApp @0x08008000`* → *GUI Connect → Enter Bootloader → `0xB0` → ACK → reset → BL* → *Browse `firmware.hex` → Flash (sectors 2-5, verify, activate)* → *Reset → new app runs*.

---

## Project Structure

```
STM32_Bootloader_Project/
├── README.md
 ├── docs/
 │   ├── images/
 │   │   ├── architecture.svg     # System architecture
 │   │   ├── memory_map.svg       # Flash & RAM layout
 │   │   ├── protocol.svg         # UART packet & command set
 │   │   ├── boot_flow.svg        # Boot decision + flash phases
 │   │   └── handover.svg         # Bootloader ↔ App handover (3 flows)
│   └── screenshots/
│       ├── gui_main.png         # Real screenshot — idle
│       ├── gui_file_loaded.png  # Real screenshot — file analyzed
│       ├── gui_flashing.png     # Real screenshot — writing
│       ├── gui_complete.png     # Real screenshot — done
│       └── steps/               # 23 step-by-step screenshots (no board)
│           ├── 01_disconnected_idle.png
│           ├── 02_connected_simulated.png
│           ├── 03_device_info_get_version.png ... 23_overview_all_populated.png
├── firmware/
│   ├── bootloader/              # Bootloader (32 K, ST-Link)
│   │   ├── platformio.ini       # genericSTM32F401CC, CMSIS, ldscript
│   │   ├── CustomLinkerScript.ld
│   │   ├── include/
│   │   │   ├── APP/bootloader.h # AppInfo @ 0x194, BOOTLOADER_OK …
│   │   │   ├── MCAL/ (FLASH, CRC, UART, RCC, GPIO, …)
│   │   │   └── HAL/  (HSERIAL, MCU)
│   │   └── src/
│   │       ├── main.c           # Boot decision + Bootloader_Start
│   │       ├── APP/bootloader.c # Protocol + Flash handlers
│   │       └── MCAL/ HAL/
│   └── application/             # Demo app (208 K)
│       ├── platformio.ini
│       ├── CustomLinkerScript.ld
│       ├── src/main.c           # LedApp + Bootloader_Interface_init
│       └── src/APP/ (LedApp.c, bootloader_interface.c)
 └── python_gui/
     ├── main.py                  # Entry: setup_logging + QApp + MainWindow
     ├── requirements.txt         # PyQt5, pyserial, pyelftools
     ├── setup.py
     ├── debug.py                 # CLI packet tester / interactive
     ├── bootloader/
     │   ├── protocol.py          # Packet, CRC, sectors, commands
     │   ├── uart_handler.py      # UARTHandler — send_command + ERASE/WRITE/READ
     │   ├── app_commands.py      # AppCommandsHandler — 0xB0 enter-BL
     │   └── exceptions.py
     ├── parsers/
     │   ├── base_parser.py       # FirmwareImage, MemorySegment
     │   ├── bin_parser.py
     │   ├── hex_parser.py
     │   ├── elf_parser.py
     │   └── parser_factory.py
     ├── gui/
     │   ├── main_window.py       # MainWindow + FlashWorker (QThread)
     │   └── panels/ (connection, operations, log, file, device_info)
     └── utils/ (logger.py)
 ```

### Drivers — Vendored, Not Symlinked

> **Previously:** `firmware/bootloader` HAL/MCAL/LIB were symlinks to `../../../../ArmDrivers` (outside repo) — clone would break (`23 symlinks`).
>
> **Now:** Drivers are **vendored** (real copies, not symlinks) under both `firmware/bootloader/` and `firmware/application/` — project is standalone. Source is the [ArmDrivers](https://github.com/Mohamed100100/STM32_Bootloader_Project) repo by **Eng.Gemy** (same author) — `HAL/HSERIAL_Driver`, `MCAL/{FLASH,CRC,UART,RCC,GPIO,DMA,SPI,SYSTICK,NVIC}`, `LIB/stdtypes.h`. Updates should be made in ArmDrivers then synced via `cp -rL`.

```
firmware/bootloader/include/HAL/HSERIAL_Driver/  # was → ../../../../../ArmDrivers — now real folder
firmware/bootloader/include/MCAL/FLASH_Driver/   # now real copy
... 23 paths vendored (see git log 68c1018)
```

---

## Hardware Setup

**Board:** Generic `STM32F401CC` (QFP48) — or Nucleo-F401RE (`ST-Link` onboard). Tested with `ststm32` platform.

**Wiring for UART flashing** (after bootloader is on-chip):

| STM32 Pin | USB-TTL | Note |
|-----------|---------|------|
| `PA2` (USART2_TX) | RX | Bootloader `HSERIAL` TX |
| `PA3` (USART2_RX) | TX | Bootloader RX |
| `GND` | GND | Common ground |
| `3V3` | 3V3 / VCC | Do **not** use 5 V on F401 |

> Baud `115200 8N1`, timeout `1.0 s` default (`protocol.py:34`). Bootloader listens immediately after `Bootloader_Start()` — no BOOT0 button needed (jump is via `AppInfo` / marker).

**ST-Link wiring** (first-time bootloader flash):

| ST-Link | STM32 |
|---------|-------|
| `SWDIO` | `PA13` |
| `SWCLK` | `PA14` |
| `GND` | `GND` |
| `3V3` | `3V3` |

---

## How to Run

### Prerequisites

- **PlatformIO CLI** (`pip install platformio` or VS Code extension) — for firmware
- **ST-Link** (or J-Link) + `stlink` tools — for initial bootloader programming
- **Python 3.10+** — for the GUI
- **USB-TTL adapter** (CP2102 / FT232 / CH340) — for UART flashing
- Linux: `sudo usermod -a -G dialout $USER` then re-login for serial permission

---

### 1. Flash the Bootloader (ST-Link)

One-time. This overwrites sectors 0-1 and sets up `APP_META`.

```bash
# Clone
git clone https://github.com/<you>/STM32_Bootloader_Project.git
cd STM32_Bootloader_Project

# Build bootloader (CMSIS, CustomLinkerScript.ld)
pio run -d firmware/bootloader

# Upload via ST-Link (SWD)
pio run -d firmware/bootloader -t upload

# Or with OpenOCD / st-flash manually:
# st-flash --format ihex firmware/bootloader/.pio/build/genericSTM32F401CC/firmware.hex
# openocd -f interface/stlink.cfg -f target/stm32f4x.cfg -c "program firmware/bootloader/firmware.elf verify reset exit"
```

Verify: reset board, bootloader should listen on UART2 `@115200`. GUI → `Get Version` should return `2.1.3`.

---

### 2. Flash the Application (Bootloader + GUI)

After bootloader is present, **no ST-Link needed** — use the GUI over UART.

Build the demo app (produces `.bin` / `.elf` that the GUI can parse):

```bash
pio run -d firmware/application
# Output: firmware/application/.pio/build/genericSTM32F401CC/firmware.bin
#         firmware/application/firmware.elf
#         firmware/application/firmware.bin
```

Then flash it with the GUI (see next section) — select `firmware/application/firmware.bin`, set base `0x08008000`, flash. Or flash directly via ST-Link for development:

```bash
pio run -d firmware/application -t upload
```

> The application must be linked for `0x08008000` (its `CustomLinkerScript.ld`). Flashing it to `0x08000000` will brick the bootloader.

---

### 3. Python GUI — Install & Run

#### Quick start (with venv — recommended)

```bash
cd python_gui

# Create venv
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Install deps
pip install -r requirements.txt
# PyQt5>=5.15.0, pyserial>=3.5, pyelftools>=0.29

# Run
python main.py
```

> A `.venv` is already committed as `python_gui/venv/` — you can also just `source python_gui/venv/bin/activate && python python_gui/main.py` from repo root, or use `DISPLAY=:0 python_gui/venv/bin/python python_gui/main.py` on Wayland/X11.

#### System-wide (without venv)

```bash
pip install PyQt5 pyserial pyelftools
python python_gui/main.py
```

#### What you should see

- Window `STM32 Bootloader Flash Tool v1.0` (1100×900, splitter 65/35)
- Left: **Connection** (port + baud) → **Operations** (version/chip/erase/flash) → **Progress**
- Right: **Log Panel** (colored, timestamped)

---

### 4. CLI / Debug Script

For headless testing or reverse-engineering the protocol:

```bash
# Edit port in debug.py:13
# PORT = "/dev/ttyUSB0"  # or COM3 on Windows

source python_gui/venv/bin/activate
python python_gui/debug.py
```

It runs:
1. `GET_VERSION 0x01` — prints TX/RX hex, `SOF/CMD/LEN/CRC`
2. `READ_MEMORY 0x11` at `0x08000000` len 4 — dumps response
3. **Interactive** — type hex like `AA 01 00 00 CF 23 BA C3` to send raw packet, see `ACK/NACK` parsing

Example:

```
TX: AA 01 00 00 5B 8A 7C 1E
RX: AA 79 00 04 00 02 01 03 [CRC] — ACK v2.1.3
```

---

## GUI Usage Guide

**Workflow for a typical flash:**

1. **Connect** — select port (`/dev/ttyUSB0`, `COM3`, …) + `115200` → **Connect**. Log: `✓ Connected to …`. `app_commands` serial is also bound.

2. **Check device** — **Get Version** → `2.1.3`, **Get Chip ID** → `0x0433` (`STM32F401xC` / `0x0431` = F411). Buttons call `UARTHandler.get_version()` (`0x01`) / `get_chip_id()` (`0x02`) and show `NACK` details on failure.

3. **Load firmware** — **Browse…** → pick `.bin` / `.hex` / `.elf`.
   - `.bin` prompts **Base Address** (default `0x08008000` — dialog `QInputDialog` in `operations_panel.py:436`).
   - `.hex`/`.elf` addresses are parsed from file.
   - GUI calls `ParserFactory.parse_file()` → shows **File Name, Type, Raw Size, Start/End, Entry, Segments, Sectors** + detailed `QTextEdit` with sector map (bootloader sectors flagged `⚠️`).

4. **Configure options** — ☑ **Auto-erase sectors**, ☑ **Verify after flash**, ☑ **Auto-activate** (all on by default).

5. **Flash** — **⚡ Flash Firmware** → confirm dialog (size, address, sectors, chunk `252 B`) → `FlashWorker` starts:
   - `PHASE 1 ERASE (15%)` — `erase_sector()` per app sector (warns on 0-1)
   - `PHASE 2 WRITE (60%)` — `write_memory(addr, chunk)` `0x21`, logs each `→ Chunk #n: 0x… , 252 B`
   - `PHASE 3 VERIFY (85%)` — `read_memory()` `0x11`, byte compare
   - `PHASE 4 ACTIVATE (100%)` — `activate_app(size, sectorsBitmap, addr)` `0x65`
   - Progress bar + status + cancellable via window close.

6. **Activate manually** (if auto-activate was off) — **✓ Activate** → confirms `size / start / sectors 0x..` → `activate_app()`.

7. **Jump** — **🚀 Jump to Application** (`0x08008000` by default) → `jump_to_app()` `0x51` (`allow_partial=True` — board resets).

8. **Enter Bootloader from App** — when app is running, **🔄 Enter Bootloader Mode** → sends `0xB0` via `AppCommandsHandler.enter_bootloader()` (`3.0 s` timeout), app writes marker and resets.

**Other operations:**

- **Erase Sector** — pick `Sector 0-5` (combo shows `0x0800… size [Bootloader/Application]`) → warns red on 0-1 → `erase_sector(sector)` `0x43`.
- **Mass Erase** — ☑ confirm + red button → double dialog → `mass_erase()` `0x44` (60 s) — **bricks without ST-Link!**
- **Read Memory** — addr `0x08008000`, len `1-256` → hex+ASCII dump in log.
- **Log panel** — right side, splitter-resizable, shows `✓`/`✗`/`⚠️` per phase; used for `NACK` hex debugging.

---

## Firmware Build

**PlatformIO environments:**

```ini
# firmware/bootloader/platformio.ini
[env:genericSTM32F401CC]
platform = ststm32
board = genericSTM32F401CC
framework = cmsis
build_flags = -O0
board_build.ldscript = CustomLinkerScript.ld

# firmware/application/platformio.ini
board_build.ldscript = CustomLinkerScript.ld
build_flags = -O0 -DSTM32F401xC
extra_scripts = pre:remove_startup.py
```

**Build & check:**

```bash
pio run -d firmware/bootloader -v          # bootloader ELF + BIN
pio check -d firmware/bootloader --verbose # cppcheck

pio run -d firmware/application -v
arm-none-eabi-size firmware/application/.pio/build/genericSTM32F401CC/firmware.elf
arm-none-eabi-objdump -h firmware/bootloader/.pio/build/genericSTM32F401CC/firmware.elf
```

**Linker notes** `CustomLinkerScript.ld:38`:
- `FLASH 32K @0x08000000`, `APP_META 16K @0x08008000`, `FLASH_APP 208K @0x0800C000`, `RAM 64K-4 @0x20000000` + `RAM_marker 4B @0x2000FFFC`, `LED_CFG_RAM NOLOAD @0x20000800`.
- Sections: `.isr_vector` (KEEP), `.APP_Meta_Data` (`__app_meta_start`), `.text`, `.rodata`, `.data` (`AT>FLASH`), `.bss`, `._user_heap_stack` (`_Min_Heap 0x200, _Min_Stack 0x400`).

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `Serial port not open` / `TIMEOUT` | Wrong port/baud, permissions | `ls /dev/ttyUSB*`, `dmesg`, `sudo usermod -a -G dialout $USER`, select `115200` |
| `NACK ERR_CRC (0x03)` | CRC mismatch | Check wiring, use venv deps, verify `calculate_crc32_stm32` (LE word + pad `0xFF`) — log shows `received vs calculated` |
| `ERR_INVALID_SECTOR (0x0B)` | Sector 6-7 or bad num | Valid `0-5` only; GUI restricts combo to `0-5` |
| `GET_VERSION` fails | Bootloader not running | Board in app (no jump)? Press reset, or send `0xB0` from app, or flash BL via ST-Link |
| `App not jumping` | `magic != DEADBEEF` or `marker` set | Flash via GUI with **Auto-activate** on; check `APP_META` via `Read Memory 0x08008000 len 16` |
| `Bricked` (no UART, no app) | Erased sector 0-1 / mass erase | Recover via **ST-Link** + `pio run -d firmware/bootloader -t upload` |
| PyQt `Could not load Qt platform` (Wayland) | `WAYLAND_DISPLAY` set | `QT_QPA_PLATFORM=xcb DISPLAY=:0 python_gui/venv/bin/python python_gui/main.py` |
| `ModuleNotFoundError: PyQt5` | Not installed in env | `source venv/bin/activate && pip install -r requirements.txt` — use `venv` python |

Enable verbose logging: `main.py:21` sets `DEBUG` — logs show every `Created packet: CMD=.. CRC=..` and `Received chunk: ..`.

---

## License

MIT — see `LICENSE` (add if needed). This project is for educational / ITI ARM coursework. Use at your own risk — flash operations can brick hardware; always keep an ST-Link handy.

---

<p align="center">
  <sub>Built with ❤️ for STM32 — Bootloader <code>2.1.3</code> • Protocol <code>SOF 0xAA</code> • Host <code>PyQt5</code> • Target <code>CMSIS</code></sub>
</p>
