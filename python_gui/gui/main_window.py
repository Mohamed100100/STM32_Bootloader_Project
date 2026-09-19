"""
Main Application Window - Modified Flash Worker
"""

import sys
import logging
from pathlib import Path
from typing import Optional

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QMessageBox, QApplication, QSplitter,
    QTextEdit, QScrollArea
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont

from .panels.connection_panel import ConnectionPanel
from .panels.operations_panel import OperationsPanel
from .panels.log_panel import LogPanel

from bootloader.uart_handler import UARTHandler
from bootloader.protocol import (
    get_sectors_for_range, is_bootloader_sector,
    SECTOR_INFO, APP_START, MAX_DATA_SIZE
)
from parsers import ParserFactory, FirmwareImage

from bootloader.app_commands import (
    AppCommandsHandler,
    BOOTLOADER_ENTRY_MARKER,
    BOOTLOADER_MARKER_ADDRESS
)

logger = logging.getLogger(__name__)


# Maximum payload for write = 255 bytes (address takes 4 bytes from payload)
# So max data per chunk = 255 - 4 = 251 bytes
# But we'll use 252 to keep it aligned to 4 bytes
MAX_WRITE_CHUNK = 252


class FlashWorker(QThread):
    """Worker thread for flashing firmware"""
    
    progress = pyqtSignal(int)
    status = pyqtSignal(str)
    log_message = pyqtSignal(str, str)
    finished = pyqtSignal(bool, str)
    
    def __init__(self, uart: UARTHandler, firmware: FirmwareImage, 
                 verify: bool = True, auto_erase: bool = True,
                 auto_activate: bool = True,
                 chunk_size: int = MAX_WRITE_CHUNK):
        super().__init__()
        self.uart = uart
        self.firmware = firmware
        self.verify = verify
        self.auto_erase = auto_erase
        self.auto_activate = auto_activate
        self.chunk_size = min(chunk_size, MAX_WRITE_CHUNK)
        self._cancelled = False
    
    def cancel(self):
        self._cancelled = True
    
    def log(self, message: str, level: str = "info"):
        self.log_message.emit(message, level)
    
    def run(self):
        """Execute flash operation"""
        try:
            self.status.emit("Starting flash operation...")
            self.progress.emit(0)

            min_addr, max_addr = self.firmware.address_range
            total_bytes = self.firmware.total_size

            self.log(f"Firmware: {total_bytes} bytes (0x{total_bytes:X})")
            self.log(f"Address range: 0x{min_addr:08X} - 0x{max_addr:08X}")
            self.log(f"Chunk size: {self.chunk_size} bytes")
            self.log("-" * 50)

            # Get sectors
            sectors = get_sectors_for_range(min_addr, max_addr)
            app_sectors = [s for s in sectors if not is_bootloader_sector(s)]

            # Create sectors bitmap (1 byte)
            sectors_bitmap = 0
            for s in app_sectors:
                sectors_bitmap |= (1 << s)

            self.log(f"Sectors: {app_sectors} (bitmap: 0x{sectors_bitmap:02X})")

            # ================================================================
            # PHASE 1: ERASE
            # ================================================================
            if self.auto_erase and app_sectors:
                self.log("")
                self.log("PHASE 1: ERASE")
                self.log("-" * 30)

                for i, sector in enumerate(app_sectors):
                    if self._cancelled:
                        self.finished.emit(False, "Cancelled")
                        return

                    self.log(f"  Erasing sector {sector}...")
                    self.status.emit(f"Erasing sector {sector}...")

                    success, msg = self.uart.erase_sector(sector)

                    if not success:
                        self.log(f"  ✗ Failed: {msg}", "error")
                        self.finished.emit(False, f"Erase sector {sector} failed")
                        return

                    self.log(f"  ✓ Sector {sector} erased", "success")
                    self.progress.emit(int(15 * (i + 1) / len(app_sectors)))

                self.log("Phase 1 complete", "success")
            else:
                self.log("Phase 1: SKIPPED")
                self.progress.emit(15)

            # ================================================================
            # PHASE 2: WRITE
            # ================================================================
            self.log("")
            self.log("PHASE 2: WRITE")
            self.log("-" * 30)
            self.status.emit("Writing firmware...")

            bytes_written = 0
            chunk_count = 0

            for segment in self.firmware.segments:
                address = segment.address
                data = segment.data

                self.log(f"  Segment: 0x{address:08X}, {len(data)} bytes")

                for offset in range(0, len(data), self.chunk_size):
                    if self._cancelled:
                        self.finished.emit(False, "Cancelled")
                        return

                    chunk = data[offset:offset + self.chunk_size]
                    chunk_addr = address + offset
                    chunk_count += 1

                    # LOG EACH CHUNK BEING SENT
                    self.log(f"    → Chunk #{chunk_count}: 0x{chunk_addr:08X}, {len(chunk)} bytes")

                    success, msg = self.uart.write_memory(chunk_addr, chunk)

                    if not success:
                        self.log(f"  ✗ Write failed at 0x{chunk_addr:08X}", "error")
                        self.finished.emit(False, f"Write failed at 0x{chunk_addr:08X}")
                        return

                    bytes_written += len(chunk)
                    progress = 15 + int(45 * bytes_written / total_bytes)
                    self.progress.emit(progress)
                    self.status.emit(f"Writing: {bytes_written}/{total_bytes} bytes")

            self.log(f"  Written: {bytes_written} bytes in {chunk_count} chunks")
            self.log("Phase 2 complete", "success")

            # ================================================================
            # PHASE 3: VERIFY
            # ================================================================
            if self.verify:
                self.log("")
                self.log("PHASE 3: VERIFY")
                self.log("-" * 30)
                self.status.emit("Verifying...")

                bytes_verified = 0
                verify_chunk_count = 0

                for segment in self.firmware.segments:
                    address = segment.address
                    data = segment.data

                    for offset in range(0, len(data), self.chunk_size):
                        if self._cancelled:
                            self.finished.emit(False, "Cancelled")
                            return

                        chunk = data[offset:offset + self.chunk_size]
                        chunk_addr = address + offset
                        verify_chunk_count += 1

                        success, read_data, _ = self.uart.read_memory(chunk_addr, len(chunk))

                        if not success:
                            self.log(f"  ✗ Read failed at 0x{chunk_addr:08X}", "error")
                            self.finished.emit(False, f"Verify read failed")
                            return

                        if read_data != chunk:
                            self.log(f"  ✗ Mismatch at 0x{chunk_addr:08X}", "error")
                            self.finished.emit(False, f"Verify mismatch")
                            return

                        bytes_verified += len(chunk)
                        progress = 60 + int(25 * bytes_verified / total_bytes)
                        self.progress.emit(progress)

                self.log(f"  Verified: {bytes_verified} bytes ({verify_chunk_count} chunks)")
                self.log("Phase 3 complete", "success")
            else:
                self.log("")
                self.log("Phase 3: SKIPPED")
                self.progress.emit(85)

            # ================================================================
            # PHASE 4: ACTIVATE
            # ================================================================
            if self.auto_activate:
                self.log("")
                self.log("PHASE 4: ACTIVATE")
                self.log("-" * 30)
                self.status.emit("Activating...")
                self.progress.emit(90)
                
                self.log(f"  App size:   {total_bytes} bytes (0x{total_bytes:X})")
                self.log(f"  Start addr: 0x{min_addr:08X}")
                self.log(f"  Sectors:    0x{sectors_bitmap:02X} ({app_sectors})")
                
                success, msg = self.uart.activate_app(total_bytes, sectors_bitmap, min_addr)
                
                if not success:
                    self.log(f"  ✗ Activation failed: {msg}", "error")
                    self.finished.emit(False, "Activation failed")
                    return
                
                self.log("Phase 4 complete: Application activated", "success")
            else:
                self.log("")
                self.log("Phase 4: SKIPPED (manual activation required)")
                self.progress.emit(95)

            # ================================================================
            # COMPLETE
            # ================================================================
            self.progress.emit(100)
            self.status.emit("Flash complete!")

            self.log("")
            self.log("=" * 50)
            self.log(f"✓ SUCCESS", "success")
            self.log(f"  Size:    {total_bytes} bytes")
            self.log(f"  Sectors: {app_sectors}")
            self.log(f"  Verify:  {'Yes' if self.verify else 'No'}")
            self.log(f"  Active:  {'Yes' if self.auto_activate else 'No'}")
            self.log("=" * 50)

            self.finished.emit(True, f"Successfully flashed {total_bytes} bytes")

        except Exception as e:
            self.log(f"Exception: {str(e)}", "error")
            self.finished.emit(False, f"Error: {str(e)}")


class MainWindow(QMainWindow):
    """Main application window"""
    
    def __init__(self):
        super().__init__()
        
        self.uart = UARTHandler()
        self.app_commands = AppCommandsHandler()  # NEW
        self.firmware: Optional[FirmwareImage] = None
        self.firmware_path: str = ""
        self.flash_worker: Optional[FlashWorker] = None
        
        self.init_ui()
        self.connect_signals()
    
    def init_ui(self):
        """Initialize user interface"""
        self.setWindowTitle("STM32 Bootloader Flash Tool v1.0")
        self.setMinimumSize(900, 800)
        self.resize(1100, 950)
        
        # Central widget
        central = QWidget()
        self.setCentralWidget(central)
        
        # Main layout - horizontal splitter
        main_layout = QHBoxLayout(central)
        
        # Create splitter for resizable panels
        splitter = QSplitter(Qt.Horizontal)
        
        # === Left Panel: Connection + Operations ===
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(5, 5, 5, 5)
        
        # Connection Panel
        self.connection_panel = ConnectionPanel()
        left_layout.addWidget(self.connection_panel)
        
        # Operations Panel (scrollable)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        
        self.operations_panel = OperationsPanel()
        scroll_area.setWidget(self.operations_panel)
        
        left_layout.addWidget(scroll_area)
        
        # === Right Panel: Log ===
        self.log_panel = LogPanel()
        self.log_panel.setMinimumWidth(350)
        
        # Add to splitter
        splitter.addWidget(left_widget)
        splitter.addWidget(self.log_panel)
        
        # Set initial sizes (65% left, 35% right)
        splitter.setSizes([700, 400])
        
        main_layout.addWidget(splitter)
        
        # Status bar
        self.statusBar().showMessage("Disconnected")
        
        # Initial state
        self.set_controls_enabled(False)
    
    def connect_signals(self):
        """Connect signals to slots"""
        
        # Connection panel
        self.connection_panel.connect_clicked.connect(self.on_connect)
        self.connection_panel.disconnect_clicked.connect(self.on_disconnect)
        self.connection_panel.refresh_clicked.connect(self.on_refresh_ports)
        
        # Operations panel - Device info
        self.operations_panel.get_version_clicked.connect(self.on_get_version)
        self.operations_panel.get_chip_id_clicked.connect(self.on_get_chip_id)
        
        # Operations panel - Other operations
        self.operations_panel.erase_sector_clicked.connect(self.on_erase_sector)
        self.operations_panel.mass_erase_clicked.connect(self.on_mass_erase)
        self.operations_panel.file_selected.connect(self.on_file_selected)
        self.operations_panel.flash_clicked.connect(self.on_flash)
        self.operations_panel.read_memory_clicked.connect(self.on_read_memory)
        self.operations_panel.jump_clicked.connect(self.on_jump_to_app)
        self.operations_panel.enter_bootloader_clicked.connect(self.on_enter_bootloader)  # CHANGED
        self.operations_panel.activate_clicked.connect(self.on_activate)
        
        # Initial port refresh
        self.on_refresh_ports()
    
    def set_controls_enabled(self, enabled: bool):
        """Enable/disable controls based on connection state"""
        self.operations_panel.set_enabled(enabled)
    
    def log(self, message: str, level: str = "info"):
        """Add message to log panel"""
        self.log_panel.log(message, level)
    
    # =========================================================================
    # Connection Slots
    # =========================================================================
    
    def on_refresh_ports(self):
        """Refresh available ports"""
        ports = UARTHandler.get_port_names()
        self.connection_panel.set_ports(ports)
        self.log(f"Found {len(ports)} serial port(s)")
    
    def on_connect(self, port: str, baudrate: int):
        """Connect to device"""
        success, msg = self.uart.connect(port, baudrate)
        
        if success:
            self.log(f"✓ Connected to {port} at {baudrate} baud", "success")
            self.connection_panel.set_connected(True)
            self.statusBar().showMessage(f"Connected: {port}")
            self.set_controls_enabled(True)
            
            # Set serial port for app commands handler
            self.app_commands.set_serial_port(self.uart.serial)
        else:
            self.log(f"✗ {msg}", "error")
            QMessageBox.critical(self, "Connection Error", msg)
    
    def on_disconnect(self):
        """Disconnect from device"""
        self.uart.disconnect()
        self.log("Disconnected")
        self.connection_panel.set_connected(False)
        self.statusBar().showMessage("Disconnected")
        self.set_controls_enabled(False)
        self.operations_panel.clear_device_info()
    
    # =========================================================================
    # Device Info Slots
    # =========================================================================
    
    def on_get_version(self):
        """Get bootloader version"""
        self.log("Reading bootloader version...")
        
        success, version, error_details = self.uart.get_version()
        
        if success and version:
            version_str = f"{version[0]}.{version[1]}.{version[2]}"
            self.operations_panel.set_version(version_str)
            self.log(f"✓ Bootloader version: {version_str}", "success")
        else:
            self.log("✗ Failed to get version", "error")
            if error_details:
                for line in error_details.split('\n'):
                    self.log(f"  {line}", "error")
            QMessageBox.warning(
                self, 
                "Error", 
                f"Failed to get bootloader version\n\n{error_details}"
            )
    
    def on_get_chip_id(self):
        """Get chip ID"""
        self.log("Reading chip ID...")
        
        success, chip_id, error_details = self.uart.get_chip_id()
        
        if success and chip_id:
            chip_id_str = f"0x{chip_id:04X}"
            self.operations_panel.set_chip_id(chip_id_str)
            self.log(f"✓ Chip ID: {chip_id_str}", "success")
            
            chip_names = {
                0x0431: "STM32F411xC/xE",
                0x0433: "STM32F401xB/xC",
                0x0423: "STM32F401xD/xE",
                0x0413: "STM32F405/407/415/417",
                0x0419: "STM32F42x/43x",
                0x0434: "STM32F469/479",
                0x0449: "STM32F74x/75x",
                0x0451: "STM32F76x/77x",
            }
            chip_name = chip_names.get(chip_id, "Unknown")
            if chip_name != "Unknown":
                self.log(f"  Chip: {chip_name}")
        else:
            self.log("✗ Failed to get chip ID", "error")
            if error_details:
                for line in error_details.split('\n'):
                    self.log(f"  {line}", "error")
            QMessageBox.warning(
                self, 
                "Error", 
                f"Failed to get chip ID\n\n{error_details}"
            )
    
    # =========================================================================
    # Erase Slots
    # =========================================================================
    
    def on_erase_sector(self, sector: int):
        """Erase specific sector"""
        if is_bootloader_sector(sector):
            reply = QMessageBox.warning(
                self, "⚠️ Bootloader Sector",
                f"Sector {sector} contains bootloader code!\n\n"
                "Erasing this sector will BRICK your device!\n\n"
                "Are you ABSOLUTELY sure you want to continue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        
        info = SECTOR_INFO.get(sector, {})
        size_kb = info.get("size", 0) // 1024
        
        reply = QMessageBox.question(
            self, "Confirm Erase",
            f"Erase Sector {sector}?\n\n"
            f"Address: 0x{info.get('start', 0):08X} - 0x{info.get('end', 0):08X}\n"
            f"Size: {size_kb} KB\n\n"
            "This cannot be undone!",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.log(f"Erasing sector {sector}...")
            self.operations_panel.set_progress(0)
            self.operations_panel.set_status(f"Erasing sector {sector}...")
            
            success, msg = self.uart.erase_sector(sector)
            
            if success:
                self.log(f"✓ {msg}", "success")
                self.operations_panel.set_progress(100)
                self.operations_panel.set_status("Erase complete")
            else:
                self.log(f"✗ {msg}", "error")
                self.operations_panel.set_status("Erase failed")
                QMessageBox.critical(self, "Erase Error", msg)
    
    def on_mass_erase(self):
        """Mass erase all Flash"""
        reply = QMessageBox.warning(
            self, "⚠️ DANGER - Mass Erase",
            "🚨 THIS WILL ERASE ALL FLASH MEMORY! 🚨\n\n"
            "Including:\n"
            "• Bootloader (Sectors 0-1)\n"
            "• Application (Sectors 2-5)\n\n"
            "Your device will be BRICKED and require\n"
            "a programmer (ST-Link) to recover!\n\n"
            "Are you ABSOLUTELY sure?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            reply2 = QMessageBox.critical(
                self, "Final Confirmation",
                "LAST CHANCE!\n\nClick Yes to proceed with mass erase.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply2 == QMessageBox.Yes:
                self.log("⚠️ Performing mass erase...", "warning")
                self.operations_panel.set_progress(0)
                self.operations_panel.set_status("Mass erasing...")
                
                success, msg = self.uart.mass_erase()
                
                if success:
                    self.log(f"✓ {msg}", "success")
                    self.operations_panel.set_progress(100)
                    self.operations_panel.set_status("Mass erase complete")
                else:
                    self.log(f"✗ {msg}", "error")
                    self.operations_panel.set_status("Mass erase failed")
                    QMessageBox.critical(self, "Mass Erase Error", msg)
    
    # =========================================================================
    # File Selection Slot
    # =========================================================================
    
    def on_file_selected(self, file_path: str, base_address: int):
        """Handle file selection - parse and display info"""
        self.log(f"Loading firmware: {file_path}")
        self.log("-" * 50)
        
        file_ext = Path(file_path).suffix.lower()
        is_binary = file_ext == '.bin'
        
        file_type_map = {
            '.bin': 'Binary',
            '.hex': 'Intel HEX',
            '.ihex': 'Intel HEX',
            '.elf': 'ELF',
            '.out': 'ELF',
            '.axf': 'ELF'
        }
        file_type = file_type_map.get(file_ext, 'Unknown')
        
        if is_binary:
            self.log(f"Binary file - using base address: 0x{base_address:08X}")
            self.firmware = ParserFactory.parse_file(file_path, base_address=base_address)
        else:
            self.firmware = ParserFactory.parse_file(file_path)
        
        if not self.firmware:
            self.log("✗ Failed to parse firmware file", "error")
            self.operations_panel.clear_firmware_info()
            QMessageBox.critical(self, "Parse Error", "Failed to parse firmware file")
            return
        
        self.firmware_path = file_path
        
        file_name = Path(file_path).name
        raw_size = self.firmware.total_size
        start_addr, end_addr = self.firmware.address_range
        entry_point = self.firmware.entry_point
        
        segments = [(seg.address, len(seg.data)) for seg in self.firmware.segments]
        sectors = get_sectors_for_range(start_addr, end_addr)
        
        self.operations_panel.set_firmware_info(
            file_name=file_name,
            file_type=file_type,
            raw_size=raw_size,
            start_addr=start_addr,
            end_addr=end_addr,
            entry_point=entry_point,
            segments=segments,
            sectors=sectors
        )
        
        # Detailed logging
        self.log(f"✓ File loaded successfully ({file_type})", "success")
        self.log("")
        self.log("=" * 55)
        self.log(f"{'FIRMWARE ANALYSIS':^55}")
        self.log("=" * 55)
        self.log(f"  File Name:     {file_name}")
        self.log(f"  File Type:     {file_type}")
        self.log(f"  Raw Data Size: {raw_size} bytes (0x{raw_size:X})")
        
        if raw_size >= 1024:
            self.log(f"                 ({raw_size/1024:.2f} KB)")
        
        self.log(f"  Start Address: 0x{start_addr:08X}")
        self.log(f"  End Address:   0x{end_addr:08X}")
        self.log(f"  Address Range: {end_addr - start_addr} bytes")
        
        if entry_point:
            self.log(f"  Entry Point:   0x{entry_point:08X}")
        else:
            self.log(f"  Entry Point:   Not specified")
        
        # Calculate chunks
        num_chunks = (raw_size + MAX_WRITE_CHUNK - 1) // MAX_WRITE_CHUNK
        self.log(f"  Write Chunks:  {num_chunks} (max {MAX_WRITE_CHUNK} bytes each)")
        
        self.log("")
        self.log(f"SEGMENTS ({len(segments)}):")
        self.log("-" * 45)
        for i, (addr, size) in enumerate(segments):
            seg_end = addr + size
            self.log(f"  Segment {i}:")
            self.log(f"    Start:  0x{addr:08X}")
            self.log(f"    End:    0x{seg_end:08X}")
            self.log(f"    Size:   {size} bytes")
        
        self.log("")
        self.log(f"FLASH SECTORS REQUIRED ({len(sectors)}):")
        self.log("-" * 45)
        
        for sector in sectors:
            if sector in SECTOR_INFO:
                info = SECTOR_INFO[sector]
                size_kb = info["size"] // 1024
                
                if is_bootloader_sector(sector):
                    self.log(f"  ⚠️ Sector {sector}: [BOOTLOADER]", "warning")
                else:
                    self.log(f"  ✓ Sector {sector}: [Application]", "success")
                self.log(f"      0x{info['start']:08X} - 0x{info['end']:08X} ({size_kb} KB)")
        
        self.log("=" * 55)
    
    # =========================================================================
    # Flash Slot
    # =========================================================================
    
    def on_flash(self, file_path: str, verify: bool, base_address: int):
        """Flash firmware"""
        if not self.firmware:
            self.log("✗ No firmware loaded", "error")
            QMessageBox.warning(self, "No Firmware", "Please select a firmware file first")
            return
        
        start_addr, end_addr = self.firmware.address_range
        sectors = get_sectors_for_range(start_addr, end_addr)
        
        # Check for bootloader sectors
        bootloader_sectors = [s for s in sectors if is_bootloader_sector(s)]
        if bootloader_sectors:
            reply = QMessageBox.warning(
                self, "⚠️ Bootloader Warning",
                f"Firmware overlaps with bootloader sectors: {bootloader_sectors}\n\n"
                "This may BRICK your device!\n\n"
                "Continue anyway?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        
        # Confirmation dialog
        auto_erase = self.operations_panel.get_auto_erase_enabled()
        
        reply = QMessageBox.question(
            self, "Confirm Flash",
            f"Flash firmware?\n\n"
            f"File: {Path(file_path).name}\n"
            f"Size: {self.firmware.total_size} bytes ({self.firmware.total_size/1024:.2f} KB)\n"
            f"Address: 0x{start_addr:08X} - 0x{end_addr:08X}\n"
            f"Sectors: {sectors}\n"
            f"Auto-Erase: {'Yes' if auto_erase else 'No'}\n"
            f"Verify: {'Yes' if verify else 'No'}\n"
            f"Chunk Size: {MAX_WRITE_CHUNK} bytes",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.log("=" * 60)
            self.log("STARTING FLASH OPERATION")
            self.log("=" * 60)

            self.operations_panel.set_progress(0)
            self.operations_panel.set_status("Starting...")
            self.operations_panel.set_enabled(False)

            auto_erase = self.operations_panel.get_auto_erase_enabled()
            auto_activate = self.operations_panel.get_auto_activate_enabled()

            self.flash_worker = FlashWorker(
                self.uart, 
                self.firmware, 
                verify=verify, 
                auto_erase=auto_erase,
                auto_activate=auto_activate,
                chunk_size=MAX_WRITE_CHUNK
            )
            self.flash_worker.progress.connect(self.operations_panel.set_progress)
            self.flash_worker.status.connect(self.operations_panel.set_status)
            self.flash_worker.log_message.connect(self.log)
            self.flash_worker.finished.connect(self.on_flash_finished)
            self.flash_worker.start()
    
    def on_flash_finished(self, success: bool, message: str):
        """Handle flash completion"""
        self.operations_panel.set_enabled(True)
        
        if success:
            self.log(f"✓ {message}", "success")
            self.operations_panel.set_status("Flash complete!")
            QMessageBox.information(self, "Flash Complete", message)
        else:
            self.log(f"✗ {message}", "error")
            self.operations_panel.set_status("Flash failed!")
            QMessageBox.critical(self, "Flash Error", message)
        
        self.flash_worker = None
    
    # =========================================================================
    # Read Memory Slot
    # =========================================================================
    
    def on_read_memory(self, address: int, length: int):
        """Read memory from device"""
        self.log(f"Reading {length} bytes from 0x{address:08X}...")
        self.log("-" * 50)
        
        result = self.uart.read_memory(address, length)
        success = result[0]
        data = result[1]
        error_details = result[2] if len(result) > 2 else ""
        
        if success:
            self.log(f"✓ Read {len(data)} bytes:", "success")
            
            if data:
                self.log("")
                for i in range(0, len(data), 16):
                    chunk = data[i:i+16]
                    hex_part = ' '.join(f'{b:02X}' for b in chunk)
                    ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
                    self.log(f"  0x{address+i:08X}: {hex_part:<48} |{ascii_part}|")
                self.log("")
            else:
                self.log("  (No data)", "warning")
        else:
            self.log(f"✗ Failed to read memory", "error")
            if error_details:
                for line in str(error_details).split('\n'):
                    if line.strip():
                        self.log(f"  {line}", "error")
    
    # =========================================================================
    # Jump and Reset Slots
    # =========================================================================
    
    def on_jump_to_app(self, address: int):
        """Jump to application"""
        reply = QMessageBox.question(
            self, "Jump to Application",
            f"Jump to application at 0x{address:08X}?\n\n"
            "Bootloader will transfer control to the application.",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.log(f"Jumping to application at 0x{address:08X}...")
            success, msg = self.uart.jump_to_app(address)
            
            if success:
                self.log(f"✓ {msg}", "success")
            else:
                self.log(f"✗ {msg}", "error")
    
    def on_enter_bootloader(self):
        """Send command to application to enter bootloader mode"""
        reply = QMessageBox.question(
            self, "Enter Bootloader Mode",
            "Send bootloader entry command to running application?\n\n"
            "This command:\n"
            "1. Sends 0xB0 command to application\n"
            "2. Application writes marker to RAM\n"
            "3. Application performs system reset\n"
            "4. Bootloader detects marker and stays active\n\n"
            "⚠️ Only works when application is running!\n\n"
            "Continue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.log("=" * 60)
            self.log("ENTER BOOTLOADER MODE")
            self.log("=" * 60)
            self.log(f"Sending command 0xB0 to application...")
            self.log("-" * 60)
            
            self.operations_panel.set_status("Sending enter bootloader command...")
            
            # Disable UI during operation
            self.operations_panel.set_enabled(False)
            QApplication.processEvents()
            
            try:
                success, detailed_msg = self.app_commands.enter_bootloader()
                
                # Log all details
                for line in detailed_msg.split('\n'):
                    if line.strip():
                        if "SUCCESS" in line or "✓" in line:
                            self.log(line, "success")
                        elif "FAILED" in line or "TIMEOUT" in line or "Error" in line:
                            self.log(line, "error")
                        else:
                            self.log(line)
                
                self.log("=" * 60)
                
                if success:
                    self.operations_panel.set_status("Command sent - device should reset")
                    
                    QMessageBox.information(
                        self, "Command Sent",
                        "Command sent successfully!\n\n"
                        "The application should:\n"
                        "1. Write marker to RAM\n"
                        "2. Reset into bootloader mode\n\n"
                        "You may need to reconnect.\n\n"
                        "Check log for details."
                    )
                else:
                    self.operations_panel.set_status("Command failed")
                    
                    QMessageBox.warning(
                        self, "Command Failed",
                        f"Failed to enter bootloader mode.\n\n"
                        "Possible reasons:\n"
                        "• Application is not running\n"
                        "• Application doesn't handle 0xB0 command\n"
                        "• Communication error\n"
                        "• Device already in bootloader mode\n\n"
                        "Check log for details."
                    )
            
            finally:
                # Re-enable UI
                self.operations_panel.set_enabled(True)
    
    # =========================================================================
    # Window Close
    # =========================================================================
    
    def closeEvent(self, event):
        """Handle window close"""
        if self.flash_worker and self.flash_worker.isRunning():
            reply = QMessageBox.question(
                self, "Operation in Progress",
                "Flash operation is in progress.\n\nCancel and exit?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.No:
                event.ignore()
                return
            
            self.flash_worker.cancel()
            self.flash_worker.wait()
        
        self.uart.disconnect()
        event.accept()

    def on_activate(self, app_size: int, sectors_bitmap: int, start_address: int):
        """Manually activate application"""
        
        if app_size == 0:
            QMessageBox.warning(
                self, "No Firmware",
                "Please load a firmware file first."
            )
            return
        
        # Get sector list for display (only bits 0-7)
        sector_list = []
        for i in range(8):
            if sectors_bitmap & (1 << i):
                sector_list.append(i)
        
        # Ensure sectors_bitmap is 1 byte
        sectors_byte = sectors_bitmap & 0xFF
        
        reply = QMessageBox.question(
            self, "Activate Application",
            f"Activate application?\n\n"
            f"Size:  {app_size} bytes (0x{app_size:X})\n"
            f"Start: 0x{start_address:08X}\n"
            f"Sectors: {sector_list} (0x{sectors_byte:02X})\n\n"
            "This will write metadata to mark the application as valid.\n\n"
            "Only do this if firmware was written and verified successfully!",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.log(f"Activating application...")
            self.log(f"  Size:  {app_size} bytes")
            self.log(f"  Start: 0x{start_address:08X}")
            self.log(f"  Sectors: 0x{sectors_byte:02X}")
            self.operations_panel.set_status("Activating...")
            
            success, msg = self.uart.activate_app(app_size, sectors_byte, start_address)
            
            if success:
                self.log(f"✓ {msg}", "success")
                self.operations_panel.set_status("Activated")
                QMessageBox.information(self, "Success", msg)
            else:
                self.log(f"✗ {msg}", "error")
                self.operations_panel.set_status("Activation failed")
                QMessageBox.critical(self, "Activation Error", msg)