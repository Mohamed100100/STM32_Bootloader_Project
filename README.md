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
> This section explains the three critical handover paths that make field updates work without ST-Link.

### 1. Bootloader Power-On Flow

**File:** `firmware/bootloader/src/main.c:57` | `firmware/bootloader/include/APP/bootloader.h:22` | `firmware/bootloader/CustomLinkerScript.ld:38`

Every reset (power-on, `System_Reset()`, debugger) lands in `Reset_Handler` → `main()`.

**Step-by-step:**

```c
// main.c:36 — Linker symbol from APP_META (Sector 2 @ 0x08008000)
extern uint32_t __app_meta_start;
uint32_t addr = (uint32_t)&__app_meta_start; // 0x08008000

// main.c:63 — AppInfo is stored as the *content* of APP_META
AppInfo_t* appInfo = (AppInfo_t*)(*(uint32_t *)AppAddress);
// AppInfo lives at 0x08008000+0x194 (after 404B vector table padding)
// typedef struct { uint8_t reserved[0x194]; uint32_t magic; uint32_t appStartAddress; uint32_t appSize; uint8_t usedSectors; }

// main.c:66 — RAM marker (last 4B of 64KB SRAM)
uint32_t * markerAddress = (uint32_t *)0x2000FFFC; // BOOTLOADER_MARKER_ADDRESS
```

**Decision (`main.c:75`):**

```c
if (appInfo->magicNumber == 0xDEADBEEF          // ACTIVATE 0x65 wrote valid marker?
 && appInfo->appStartAddress == (uint32_t)appInfo // self-consistent (points to itself @0x08008000)
 && appInfo->appSize > 0                          // non-empty firmware
 && *markerAddress != 0x11223344)                 // host app did NOT request stay-in-BL?
{
    // → Jump to application (see next section)
} else {
    *markerAddress = 0;                           // clear marker for next boot
    Bootloader_Init();  // MCU clocks + HSERIAL (UART2 @115200) + CRC
    Bootloader_Start(); // never returns — IRQ-driven loop forever
}
```

| Condition fails → why? | Result |
|---|---|
| `magic != DEADBEEF` (first flash, erased = `0xFFFFFFFF`) | Stay in bootloader — host must flash via GUI |
| `appStartAddress != appInfo` (corrupted metadata) | Stay in bootloader — safety |
| `appSize == 0` | Stay in bootloader |
| `*marker == 0x11223344` (app requested update) | **Stay in bootloader even though app is valid** — see `App→Bootloader` below |
| All pass | Jump to app |

> **No button needed** — empty Flash naturally has `0xFFFFFFFF` ≠ `DEADBEEF`, so fresh chips stay in bootloader. After successful `ACTIVATE`, next reset auto-jumps.

**Bootloader main loop (`bootloader.c:113`):**

```
Bootloader_Start() → Bootloader_ReceiveHeader() // async RX 4B header
currentState = WAIT_FOR_HEADER
while(1){} // everything happens in Bootloader_vdRXCallback() IRQ
```

`Bootloader_vdRXCallback()` (`bootloader.c:129`):
- `WAIT_FOR_HEADER` : validate `commandBuffer[0]==0xAA`, else re-arm → `ProcessHeader()` → RX `LEN+4` bytes (payload+CRC) → `WAIT_FOR_PAYLOAD`
- `WAIT_FOR_PAYLOAD` : `ProcessPayload()` (switch `CMD`) → `CheckCrc()` → handler (`Process_EraseSector`, etc.) → `SendAck/Nack` → re-arm `ReceiveHeader()` → `WAIT_FOR_HEADER`

### 2. Bootloader → Application Jump (Bootloader Jumps to App)

**Files:** `firmware/bootloader/src/main.c:75` | `firmware/bootloader/src/MCAL/util.c:5` | `firmware/bootloader/src/APP/bootloader.c:471` (alternative host command `0x51`)

**When:** Power-on with valid `AppInfo` **and** no RAM marker — the normal “run the app” case. Also host can force via GUI `🚀 Jump to Application` (`0x51`).

**Host-initiated jump (GUI):**
- GUI `jump_to_app(0x08008000)` → `UARTHandler.jump_to_app()` → `[0xAA | 0x51 | 0x0004 | 0x08008000 | CRC]` → bootloader `Process_JumpToAddress_Command()` → erases `Sector 2`, writes jump address to `&__app_meta_start`, `SendAck`, `wait_busy(1000)`, `System_Reset()` — then boot decision jumps on next reset.

**Automatic jump (no host, the common path) — Cortex-M4 sequence (`main.c:77`):**

```c
void (*AppEntryPoint)(void);
AppEntryPoint = (void (*)(void))(*(uint32_t *)(appInfo->appStartAddress + 4));
SetSP(*(uint32_t *)(appInfo->appStartAddress));
AppEntryPoint(); // never returns
```

| Step | Code | What happens | Memory |
|------|------|--------------|--------|
| 1 | `appInfo->appStartAddress` | Base of app vector table — `0x08008000` (linker `APP_META`) | Flash |
| 2 | `*(uint32_t *)0x08008000` | **Initial MSP** — top of RAM set by app linker (`_estack`) | e.g. `0x20010000` |
| 3 | `SetSP(...)` (`util.c:5` → `__set_MSP()`) | **MSP = app’s stack** — bootloader stack is abandoned | `SP` register |
| 4 | `*(uint32_t *)0x08008004` | **Reset Handler** — `Reset_Handler` of app (`startup_stm32f401xc.s`) | Flash |
| 5 | `(void (*)(void)) handler` → `handler()` | **Branch** — CPU jumps, app’s `SystemInit` + `main()` runs, bootloader is gone until next reset | — |

> **Why `SetSP` matters:** Cortex-M uses MSP at `0x08008000` word-0. Without it, app would run on bootloader’s stack (4–8 KB used) → stack corruption. `SetSP` is mandatory before any app code.

**Activation that makes this possible — `ACTIVATE 0x65` (`bootloader.c:527`):**
After GUI flashes `Write 0x21` chunks → `Activate` sends `[size 4B BE | addr 4B BE | sectors 1B]` →
```c
Flash_ProgramWord(addr + MAGIC_NUMBER_OFFSET, 0xDEADBEEF); // magic
Flash_ProgramWord(addr + APP_START_ADDRESS_OFFSET, addr);  // e.g. 0x08008000
Flash_ProgramWord(addr + APP_SIZE_OFFSET, size);
Flash_ProgramByte(addr + USED_SECTORS_OFFSET, bitmap);     // bit2+bit3 etc.
```
Next reset → `magic == DEADBEEF` → jump. Without this, bootloader would never jump even though Flash contains code.

### 3. Application → Bootloader Jump (App Requests Update)

**Files:** `firmware/application/src/APP/bootloader_interface.c:1` | `firmware/application/src/main.c:6` | `python_gui/bootloader/app_commands.py:26` | `firmware/bootloader/src/main.c:11`

**Why:** Once app is running, UART is owned by app — host cannot talk to bootloader unless app *voluntarily* resets into bootloader. This is how field updates work **without BOOT0 / power cycle**.

**Full chain (host → app → bootloader → new flash):**

```
Host GUI "🔄 Enter Bootloader Mode" clicked
  │
  ├─[1] python_gui/main_window.py:799 on_enter_bootloader()
  │     AppCommandsHandler.enter_bootloader() (app_commands.py:206)
  │     TX: [0xAA | 0xB0 | 0x0000 | CRC BE 4B]  (no payload, 8B total)
  │     timeout 3.0s, waits for ACK
  │
  ├─[2] App — bootloader_interface.c:68 RX IRQ
  │     BOOTLOADER_STATE_WAIT_FOR_HEADER → validate 0xAA → ProcessHeader() → RX 4B CRC
  │     WAIT_FOR_PAYLOAD → ProcessPayload() → CMD==0xB0 → Process_EnterBootloader_Command()
  │     ├─ Check payloadSize==0, else NACK 0x02
  │     ├─ CheckCrc(), else NACK 0x03
  │     ├─ *(uint32_t*)0x2000FFFC = 0x11223344  // write marker to RAM!
  │     ├─ SendAck([0x00]) → [0xAA | 0x79 | 0x0001 | 0x00 | CRC] // tell host OK
  │     ├─ wait_busy(1000000) // let UART finish TX (~10ms)
  │     └─ System_Reset() // util.c:25 → SCB->AIRCR = 0x05FA0004 → AIRCR SYSRESETREQ
  │
  ├─[3] MCU resets — bootloader main.c:57 runs again
  │     appInfo->magic == DEADBEEF (still valid) BUT *0x2000FFFC == 0x11223344
  │     if (... && *marker != 0x11223344) → FALSE — so no jump!
  │     *marker = 0; // clear for next normal boot
  │     Bootloader_Init() → Bootloader_Start() // stays in BL, listening
  │
  └─[4] Host sees ACK "SUCCESS: Application will reset into bootloader" (main_window.py:829)
        Host may need to reconnect (USB-TTL re-enumerates) → now GUI can flash new firmware
        via the new bootloader session: Erase → Write → Verify → Activate → reset → new app runs
```

**App code that enables this (`firmware/application/src/main.c:6`):**

```c
int main(void){
    initializeLEDApp();           // MCU + LED
    Bootloader_Interface_init();  // ← arms HSERIAL RX for 0xB0 (sets state WAIT_FOR_HEADER)
    runLEDApp();                  // blink forever — but RX IRQ still listens!
}
```

Without `Bootloader_Interface_init()`, the `0xB0` command would be ignored and host would timeout `3.0s` (`22_log_error_timeout.png`).

**Alternative host path — no app cooperation:** If app is frozen or doesn’t support `0xB0`, user can **physically reset** (NRST button) while app is valid but **must have already set marker? No — reset alone would just re-jump to app**. So `0xB0` is required for *soft* entry. For *hard* recovery: flash bootloader via **ST-Link** (`pio run -d firmware/bootloader -t upload`) — bypasses all checks.

**Timing & reliability:**
- Marker is in **SRAM** (`0x2000FFFC` = `RAM 64K-4`), not Flash — write is instant, survives `System_Reset()` but not power-off (power-off = no marker → normal jump). This is intentional.
- `wait_busy(1000000)` (~5–10 ms at 16 MHz) ensures ACK byte leaves UART before reset; otherwise host sees timeout.
- GUI shows `3.0s` timeout and `allow_partial` handling (`app_commands.py:175`) — if device resets before full RX, GUI still treats `0xAA` received as success.

**End-to-end update demo:**
```
1. Board running LedApp (blinking) @0x08008000
2. User: GUI → Connect @115200 → Enter Bootloader Mode → host sends 0xB0 → app ACK → reset → BL
3. User: Browse new firmware.hex → Flash (auto-erase sectors 2-5, write 252B chunks, verify, activate 0x65)
4. User: Reset or Jump — new app validates DEADBEEF and runs
```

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
│   │   └── boot_flow.svg        # Boot decision + flash phases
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
