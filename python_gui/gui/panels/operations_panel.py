"""
Operations Panel - Flash operations with vertical layout
"""

from PyQt5.QtWidgets import (
    QGroupBox, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QComboBox, QLineEdit, QCheckBox,
    QProgressBar, QFrame, QFileDialog, QSpinBox, QWidget,
    QTextEdit, QInputDialog, QMessageBox
)
from PyQt5.QtCore import pyqtSignal, Qt
from PyQt5.QtGui import QFont
from pathlib import Path

from bootloader.protocol import SECTOR_INFO, get_sector_info_string, is_bootloader_sector, APP_START


class SeparatorLine(QFrame):
    """Horizontal separator line"""
    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.HLine)
        self.setFrameShadow(QFrame.Sunken)


class OperationsPanel(QGroupBox):
    """Flash operation controls with vertical layout"""
    
    # Signals
    get_version_clicked = pyqtSignal()
    get_chip_id_clicked = pyqtSignal()
    erase_sector_clicked = pyqtSignal(int)
    mass_erase_clicked = pyqtSignal()
    file_selected = pyqtSignal(str, int)
    flash_clicked = pyqtSignal(str, bool, int)
    read_memory_clicked = pyqtSignal(int, int)
    jump_clicked = pyqtSignal(int)
    enter_bootloader_clicked = pyqtSignal()  # CHANGED: Replaced reset_clicked
    activate_clicked = pyqtSignal(int, int, int)

    
    def __init__(self, parent=None):
        super().__init__("Operations", parent)
        self._current_file_path = ""
        self._is_binary_file = False
        self._firmware_size = 0
        self._sectors_bitmap = 0
        self._start_address = 0
        self.init_ui()
    
    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        
        # === 1. Device Information Section ===
        self._create_info_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 2. Erase Sector Section ===
        self._create_erase_sector_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 3. Mass Erase Section ===
        self._create_mass_erase_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 4. Flash Firmware Section ===
        self._create_flash_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 5. Read Memory Section ===
        self._create_read_memory_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 6. Jump to Application Section ===
        self._create_jump_section(main_layout)
        main_layout.addWidget(SeparatorLine())
        
        # === 7. Enter Bootloader Section (CHANGED from Reset) ===
        self._create_enter_bootloader_section(main_layout)
        
        # === Progress Bar ===
        main_layout.addWidget(SeparatorLine())
        self._create_progress_section(main_layout)
        
        main_layout.addStretch()
    
    def _create_section_title(self, text: str) -> QLabel:
        """Create a styled section title"""
        label = QLabel(text)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        label.setFont(font)
        return label
    
    def _create_info_section(self, parent_layout):
        """Create device information section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("📋 Device Information"))
        
        # Info display row
        info_layout = QHBoxLayout()
        
        self.version_label = QLabel("Version: --")
        self.version_label.setStyleSheet("padding: 5px; background-color: #f0f0f0; border-radius: 3px;")
        self.version_label.setMinimumWidth(150)
        info_layout.addWidget(self.version_label)
        
        self.chip_id_label = QLabel("Chip ID: --")
        self.chip_id_label.setStyleSheet("padding: 5px; background-color: #f0f0f0; border-radius: 3px;")
        self.chip_id_label.setMinimumWidth(150)
        info_layout.addWidget(self.chip_id_label)
        
        info_layout.addStretch()
        section.addLayout(info_layout)
        
        # Buttons row
        buttons_layout = QHBoxLayout()
        
        self.get_version_btn = QPushButton("🔍 Get Version")
        self.get_version_btn.setMinimumWidth(130)
        self.get_version_btn.setToolTip("Get bootloader version from device")
        self.get_version_btn.clicked.connect(self.get_version_clicked.emit)
        buttons_layout.addWidget(self.get_version_btn)
        
        self.get_chip_id_btn = QPushButton("🔍 Get Chip ID")
        self.get_chip_id_btn.setMinimumWidth(130)
        self.get_chip_id_btn.setToolTip("Get chip ID from device")
        self.get_chip_id_btn.clicked.connect(self.get_chip_id_clicked.emit)
        buttons_layout.addWidget(self.get_chip_id_btn)
        
        buttons_layout.addStretch()
        section.addLayout(buttons_layout)
        
        parent_layout.addLayout(section)
    
    def _create_erase_sector_section(self, parent_layout):
        """Create erase sector section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("🗑️ Erase Sector"))
        
        # Controls row
        controls = QHBoxLayout()
        
        controls.addWidget(QLabel("Select Sector:"))
        
        self.sector_combo = QComboBox()
        self.sector_combo.setMinimumWidth(400)
        
        # Populate with sector info - ONLY sectors 0-5
        for sector_num in range(6):
            info = SECTOR_INFO[sector_num]
            size_kb = info["size"] // 1024
            text = f"Sector {sector_num}: 0x{info['start']:08X} - 0x{info['end']:08X} ({size_kb}KB) [{info['name']}]"
            self.sector_combo.addItem(text, sector_num)
        
        # Default to sector 2 (first application sector)
        self.sector_combo.setCurrentIndex(2)
        self.sector_combo.currentIndexChanged.connect(self._on_sector_changed)
        controls.addWidget(self.sector_combo)
        
        self.erase_sector_btn = QPushButton("🗑️ Erase Selected Sector")
        self.erase_sector_btn.setMinimumWidth(180)
        self.erase_sector_btn.clicked.connect(self._on_erase_sector)
        controls.addWidget(self.erase_sector_btn)
        
        controls.addStretch()
        section.addLayout(controls)
        
        # Warning label
        self.sector_warning_label = QLabel("")
        self.sector_warning_label.setStyleSheet("color: orange; font-style: italic;")
        section.addWidget(self.sector_warning_label)
        self._on_sector_changed(2)
        
        parent_layout.addLayout(section)
    
    def _on_sector_changed(self, index):
        """Handle sector selection change"""
        sector = self.sector_combo.currentData()
        if is_bootloader_sector(sector):
            self.sector_warning_label.setText("⚠️ WARNING: This sector contains bootloader code! Erasing may brick the device!")
            self.sector_warning_label.setStyleSheet("color: red; font-weight: bold;")
        else:
            self.sector_warning_label.setText("ℹ️ This sector is in the application area.")
            self.sector_warning_label.setStyleSheet("color: green;")
    
    def _on_erase_sector(self):
        """Handle erase sector button click"""
        sector = self.sector_combo.currentData()
        self.erase_sector_clicked.emit(sector)
    
    def _create_mass_erase_section(self, parent_layout):
        """Create mass erase section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("💣 Mass Erase"))
        
        # Warning
        warning = QLabel("⚠️ This will erase ALL flash memory including the bootloader!")
        warning.setStyleSheet("color: red; font-weight: bold;")
        section.addWidget(warning)
        
        # Controls row
        controls = QHBoxLayout()
        
        self.mass_erase_confirm_cb = QCheckBox("I understand, erase everything")
        self.mass_erase_confirm_cb.stateChanged.connect(self._on_mass_erase_confirm_changed)
        controls.addWidget(self.mass_erase_confirm_cb)
        
        self.mass_erase_btn = QPushButton("💣 Mass Erase All Flash")
        self.mass_erase_btn.setMinimumWidth(180)
        self.mass_erase_btn.setStyleSheet("background-color: #ffcccc;")
        self.mass_erase_btn.setEnabled(False)
        self.mass_erase_btn.clicked.connect(self.mass_erase_clicked.emit)
        controls.addWidget(self.mass_erase_btn)
        
        controls.addStretch()
        section.addLayout(controls)
        parent_layout.addLayout(section)
    
    def _on_mass_erase_confirm_changed(self, state):
        """Handle mass erase confirmation checkbox"""
        self.mass_erase_btn.setEnabled(state == Qt.Checked)
    
    def _create_flash_section(self, parent_layout):
        """Create flash firmware section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("⚡ Flash Firmware"))
        
        # File selection row
        file_row = QHBoxLayout()
        
        file_row.addWidget(QLabel("Firmware File:"))
        
        self.firmware_path_edit = QLineEdit()
        self.firmware_path_edit.setReadOnly(True)
        self.firmware_path_edit.setPlaceholderText("No file selected...")
        file_row.addWidget(self.firmware_path_edit)
        
        self.browse_btn = QPushButton("📁 Browse...")
        self.browse_btn.setMinimumWidth(100)
        self.browse_btn.clicked.connect(self._on_browse_firmware)
        file_row.addWidget(self.browse_btn)
        
        section.addLayout(file_row)
        
        # Base address row (for binary files)
        base_addr_row = QHBoxLayout()
        
        self.base_addr_label = QLabel("Base Address:")
        self.base_addr_label.setVisible(False)
        base_addr_row.addWidget(self.base_addr_label)
        
        self.base_addr_edit = QLineEdit("0x08008000")
        self.base_addr_edit.setMaximumWidth(120)
        self.base_addr_edit.setVisible(False)
        self.base_addr_edit.textChanged.connect(self._on_base_address_changed)
        base_addr_row.addWidget(self.base_addr_edit)
        
        self.base_addr_info_label = QLabel("")
        self.base_addr_info_label.setVisible(False)
        base_addr_row.addWidget(self.base_addr_info_label)
        
        base_addr_row.addStretch()
        section.addLayout(base_addr_row)
        
        # File info display
        info_grid = QGridLayout()
        
        info_grid.addWidget(QLabel("File Name:"), 0, 0)
        self.file_name_label = QLabel("--")
        info_grid.addWidget(self.file_name_label, 0, 1)
        
        info_grid.addWidget(QLabel("File Type:"), 1, 0)
        self.file_type_label = QLabel("--")
        info_grid.addWidget(self.file_type_label, 1, 1)
        
        info_grid.addWidget(QLabel("Raw Size:"), 2, 0)
        self.raw_size_label = QLabel("--")
        info_grid.addWidget(self.raw_size_label, 2, 1)
        
        info_grid.addWidget(QLabel("Start Address:"), 3, 0)
        self.start_addr_label = QLabel("--")
        info_grid.addWidget(self.start_addr_label, 3, 1)
        
        info_grid.addWidget(QLabel("End Address:"), 4, 0)
        self.end_addr_label = QLabel("--")
        info_grid.addWidget(self.end_addr_label, 4, 1)
        
        info_grid.addWidget(QLabel("Entry Point:"), 5, 0)
        self.entry_point_label = QLabel("--")
        info_grid.addWidget(self.entry_point_label, 5, 1)
        
        info_grid.addWidget(QLabel("Segments:"), 6, 0)
        self.segments_label = QLabel("--")
        info_grid.addWidget(self.segments_label, 6, 1)
        
        info_grid.addWidget(QLabel("Sectors:"), 7, 0)
        self.sectors_label = QLabel("--")
        info_grid.addWidget(self.sectors_label, 7, 1)
        
        section.addLayout(info_grid)
        
        # Sector details (scrollable text)
        self.sector_details_text = QTextEdit()
        self.sector_details_text.setReadOnly(True)
        self.sector_details_text.setFont(QFont("Consolas", 9))
        self.sector_details_text.setMaximumHeight(200)
        section.addWidget(self.sector_details_text)
        
        # Options row
        options_row = QHBoxLayout()
        
        self.verify_cb = QCheckBox("Verify after flash")
        self.verify_cb.setChecked(True)
        options_row.addWidget(self.verify_cb)
        
        self.auto_erase_cb = QCheckBox("Auto-erase sectors")
        self.auto_erase_cb.setChecked(True)
        options_row.addWidget(self.auto_erase_cb)
        
        self.auto_activate_cb = QCheckBox("Auto-activate")
        self.auto_activate_cb.setChecked(True)
        self.auto_activate_cb.setToolTip("Automatically activate app after flash+verify")
        options_row.addWidget(self.auto_activate_cb)
        
        options_row.addStretch()
        section.addLayout(options_row)
        
        # Buttons row
        buttons_row = QHBoxLayout()
        
        self.reload_btn = QPushButton("🔄 Reload")
        self.reload_btn.setMinimumWidth(100)
        self.reload_btn.setEnabled(False)
        self.reload_btn.clicked.connect(self._on_reload_firmware)
        buttons_row.addWidget(self.reload_btn)
        
        self.flash_btn = QPushButton("⚡ Flash Firmware")
        self.flash_btn.setMinimumWidth(180)
        self.flash_btn.setStyleSheet("background-color: #ccffcc; font-weight: bold;")
        self.flash_btn.setEnabled(False)
        self.flash_btn.clicked.connect(self._on_flash)
        buttons_row.addWidget(self.flash_btn)
        
        self.activate_btn = QPushButton("✓ Activate")
        self.activate_btn.setMinimumWidth(120)
        self.activate_btn.setToolTip("Manually activate application")
        self.activate_btn.setEnabled(False)
        self.activate_btn.clicked.connect(self._on_activate)
        buttons_row.addWidget(self.activate_btn)
        
        buttons_row.addStretch()
        section.addLayout(buttons_row)
        
        parent_layout.addLayout(section)
    
    def _on_activate(self):
        """Handle manual activate button click"""
        if hasattr(self, '_firmware_size') and hasattr(self, '_sectors_bitmap') and hasattr(self, '_start_address'):
            sectors_byte = self._sectors_bitmap & 0xFF
            self.activate_clicked.emit(self._firmware_size, sectors_byte, self._start_address)
        else:
            self.activate_clicked.emit(0, 0, 0)
    
    def _set_base_address_visible(self, visible: bool):
        """Show/hide base address controls"""
        self.base_addr_label.setVisible(visible)
        self.base_addr_edit.setVisible(visible)
        self.base_addr_info_label.setVisible(visible)
        self._is_binary_file = visible
        
        if visible:
            self.base_addr_info_label.setText("⚠️ Binary file - specify the load address")
            self.base_addr_info_label.setStyleSheet("color: #cc6600; font-style: italic;")
        else:
            self.base_addr_info_label.setText("")
    
    def _on_base_address_changed(self, text):
        """Handle base address text change"""
        try:
            address = self._parse_address(text)
            if address is not None:
                self.base_addr_edit.setStyleSheet("background-color: #ccffcc;")
                self.reload_btn.setEnabled(bool(self._current_file_path))
            else:
                self.base_addr_edit.setStyleSheet("background-color: #ffcccc;")
                self.reload_btn.setEnabled(False)
        except:
            self.base_addr_edit.setStyleSheet("background-color: #ffcccc;")
            self.reload_btn.setEnabled(False)
    
    def _parse_address(self, text: str) -> int:
        """Parse address string to integer"""
        text = text.strip()
        if not text:
            return None
        try:
            if text.startswith("0x") or text.startswith("0X"):
                return int(text, 16)
            else:
                return int(text)
        except ValueError:
            return None
    
    def _on_browse_firmware(self):
        """Handle browse button click"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Firmware File",
            "",
            "Firmware Files (*.bin *.hex *.elf);;Binary (*.bin);;Intel HEX (*.hex);;ELF (*.elf);;All Files (*.*)"
        )
        
        if file_path:
            self._current_file_path = file_path
            self.firmware_path_edit.setText(file_path)
            
            file_ext = Path(file_path).suffix.lower()
            is_binary = file_ext == '.bin'
            
            self._set_base_address_visible(is_binary)
            
            if is_binary:
                self._prompt_base_address()
            else:
                self.file_selected.emit(file_path, 0)
    
    def _prompt_base_address(self):
        """Prompt user to enter base address for binary file"""
        current_addr = self._parse_address(self.base_addr_edit.text())
        if current_addr is None:
            current_addr = APP_START
        
        text, ok = QInputDialog.getText(
            self,
            "Binary File - Base Address",
            "Enter the base address for the binary file:\n\n"
            "This is the address where the binary will be loaded.\n"
            "For application firmware, typically 0x08008000.\n\n"
            "Address (hex):",
            QLineEdit.Normal,
            f"0x{current_addr:08X}"
        )
        
        if ok and text:
            address = self._parse_address(text)
            if address is not None:
                self.base_addr_edit.setText(f"0x{address:08X}")
                self.file_selected.emit(self._current_file_path, address)
            else:
                QMessageBox.warning(
                    self,
                    "Invalid Address",
                    "The entered address is not valid.\n\n"
                    "Please enter a hexadecimal address (e.g., 0x08008000)"
                )
                self._prompt_base_address()
        elif ok:
            self.base_addr_edit.setText(f"0x{APP_START:08X}")
            self.file_selected.emit(self._current_file_path, APP_START)
    
    def _on_reload_firmware(self):
        """Reload firmware with new base address"""
        if not self._current_file_path:
            return
        
        base_addr = self._parse_address(self.base_addr_edit.text())
        if base_addr is None:
            QMessageBox.warning(
                self,
                "Invalid Address",
                "Please enter a valid base address."
            )
            return
        
        self.file_selected.emit(self._current_file_path, base_addr)
    
    def _on_flash(self):
        """Handle flash button click"""
        file_path = self.firmware_path_edit.text()
        verify = self.verify_cb.isChecked()
        
        base_addr = 0
        if self._is_binary_file:
            base_addr = self._parse_address(self.base_addr_edit.text())
            if base_addr is None:
                QMessageBox.warning(
                    self,
                    "Invalid Address",
                    "Please enter a valid base address for the binary file."
                )
                return
        
        if file_path:
            self.flash_clicked.emit(file_path, verify, base_addr)
    
    def _create_read_memory_section(self, parent_layout):
        """Create read memory section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("📖 Read Memory"))
        
        controls = QHBoxLayout()
        
        controls.addWidget(QLabel("Address:"))
        self.read_address_edit = QLineEdit("0x08008000")
        self.read_address_edit.setMaximumWidth(120)
        controls.addWidget(self.read_address_edit)
        
        controls.addWidget(QLabel("Length:"))
        self.read_length_spin = QSpinBox()
        self.read_length_spin.setRange(1, 256)
        self.read_length_spin.setValue(256)
        self.read_length_spin.setSuffix(" bytes")
        controls.addWidget(self.read_length_spin)
        
        self.read_memory_btn = QPushButton("📖 Read Memory")
        self.read_memory_btn.setMinimumWidth(150)
        self.read_memory_btn.clicked.connect(self._on_read_memory)
        controls.addWidget(self.read_memory_btn)
        
        controls.addStretch()
        section.addLayout(controls)
        parent_layout.addLayout(section)
    
    def _on_read_memory(self):
        """Handle read memory button click"""
        try:
            address_text = self.read_address_edit.text().strip()
            
            if address_text.startswith("0x") or address_text.startswith("0X"):
                address = int(address_text, 16)
            elif address_text.startswith("0") and len(address_text) > 1:
                try:
                    address = int(address_text, 16)
                except ValueError:
                    address = int(address_text)
            else:
                address = int(address_text)
            
            length = self.read_length_spin.value()
            
            if address < 0:
                QMessageBox.warning(self, "Invalid Address", "Address cannot be negative")
                return
            
            if length < 1 or length > 256:
                QMessageBox.warning(self, "Invalid Length", "Length must be 1-256 bytes")
                return
            
            self.read_memory_clicked.emit(address, length)
            
        except ValueError as e:
            QMessageBox.warning(
                self, 
                "Invalid Address", 
                f"Could not parse address: {self.read_address_edit.text()}\n\n"
                "Please enter a valid hex address (e.g., 0x08000000)"
            )
    
    def _create_jump_section(self, parent_layout):
        """Create jump to application section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("🚀 Jump to Application"))
        
        controls = QHBoxLayout()
        
        controls.addWidget(QLabel("Application Address:"))
        self.jump_address_edit = QLineEdit(f"0x{APP_START:08X}")
        self.jump_address_edit.setMaximumWidth(120)
        controls.addWidget(self.jump_address_edit)
        
        self.jump_btn = QPushButton("🚀 Jump to Application")
        self.jump_btn.setMinimumWidth(180)
        self.jump_btn.setStyleSheet("background-color: #cce5ff;")
        self.jump_btn.clicked.connect(self._on_jump)
        controls.addWidget(self.jump_btn)
        
        controls.addStretch()
        section.addLayout(controls)
        
        info = QLabel(f"ℹ️ Default application start address: 0x{APP_START:08X} (Sector 2)")
        info.setStyleSheet("color: gray; font-style: italic;")
        section.addWidget(info)
        
        parent_layout.addLayout(section)
    
    def _on_jump(self):
        """Handle jump button click"""
        try:
            address_text = self.jump_address_edit.text().strip()
            if address_text.startswith("0x") or address_text.startswith("0X"):
                address = int(address_text, 16)
            else:
                address = int(address_text)
            self.jump_clicked.emit(address)
        except ValueError:
            pass
    
    def _create_enter_bootloader_section(self, parent_layout):
        """Create enter bootloader mode section (REPLACES RESET SECTION)"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("🔄 Enter Bootloader Mode"))
        
        # Info label
        info_label = QLabel(
            "ℹ️ Use this when the main application is running.\n"
            "   Sends a marker to the application which will reset into bootloader mode."
        )
        info_label.setStyleSheet("color: #666666; font-style: italic;")
        section.addWidget(info_label)
        
        # Controls row
        controls = QHBoxLayout()
        
        self.enter_bootloader_btn = QPushButton("🔄 Enter Bootloader Mode")
        self.enter_bootloader_btn.setMinimumWidth(200)
        self.enter_bootloader_btn.setStyleSheet("background-color: #ffffcc; font-weight: bold;")
        self.enter_bootloader_btn.setToolTip(
            "Send command to running application to enter bootloader mode.\n\n"
            "Workflow:\n"
            "1. Application receives marker (0xDEADBEEF)\n"
            "2. Application writes marker to RAM\n"
            "3. Application performs system reset\n"
            "4. Bootloader detects marker and stays active\n\n"
            "⚠️ Only works when main application is running!"
        )
        self.enter_bootloader_btn.clicked.connect(self.enter_bootloader_clicked.emit)
        controls.addWidget(self.enter_bootloader_btn)
        
        warning_label = QLabel("⚠️ For running application only!")
        warning_label.setStyleSheet("color: #cc6600; font-weight: bold;")
        controls.addWidget(warning_label)
        
        controls.addStretch()
        section.addLayout(controls)
        
        parent_layout.addLayout(section)
    
    def _create_progress_section(self, parent_layout):
        """Create progress bar section"""
        section = QVBoxLayout()
        section.addWidget(self._create_section_title("📊 Progress"))
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setMinimumHeight(25)
        section.addWidget(self.progress_bar)
        
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: gray;")
        section.addWidget(self.status_label)
        
        parent_layout.addLayout(section)
    
    # === Public Methods ===
    
    def set_version(self, version: str):
        """Set version display"""
        self.version_label.setText(f"Version: {version}")
    
    def set_chip_id(self, chip_id: str):
        """Set chip ID display"""
        self.chip_id_label.setText(f"Chip ID: {chip_id}")
    
    def clear_device_info(self):
        """Clear device info display"""
        self.version_label.setText("Version: --")
        self.chip_id_label.setText("Chip ID: --")
    
    def set_firmware_info(self, file_name: str, file_type: str, raw_size: int, 
                          start_addr: int, end_addr: int, entry_point: int, 
                          segments: list, sectors: list):
        """Set detailed firmware file info"""
        self.file_name_label.setText(file_name)
        self.file_type_label.setText(file_type)
        
        if raw_size < 1024:
            size_str = f"{raw_size} Bytes"
        elif raw_size < 1024 * 1024:
            size_str = f"{raw_size} Bytes ({raw_size / 1024:.2f} KB)"
        else:
            size_str = f"{raw_size} Bytes ({raw_size / (1024*1024):.2f} MB)"
        self.raw_size_label.setText(size_str)
        
        self.start_addr_label.setText(f"0x{start_addr:08X}")
        self.end_addr_label.setText(f"0x{end_addr:08X}")
        
        if entry_point:
            self.entry_point_label.setText(f"0x{entry_point:08X}")
        else:
            if self._is_binary_file:
                self.entry_point_label.setText("Not available (binary file)")
            else:
                self.entry_point_label.setText("Not specified")
        
        seg_info = f"{len(segments)} segment(s)"
        self.segments_label.setText(seg_info)
        
        if sectors:
            sector_nums = ", ".join([f"Sector {s}" for s in sectors])
            total_sector_size = sum(SECTOR_INFO[s]["size"] for s in sectors if s in SECTOR_INFO)
            self.sectors_label.setText(f"{sector_nums} (Total: {total_sector_size // 1024} KB)")
        else:
            self.sectors_label.setText("None")
        
        # Detailed sector info
        details = []
        details.append("=" * 60)
        details.append(f"{'FIRMWARE ANALYSIS':^60}")
        details.append("=" * 60)
        details.append("")
        details.append(f"Memory Range: 0x{start_addr:08X} - 0x{end_addr:08X}")
        details.append(f"Total Size:   {raw_size} bytes ({raw_size/1024:.2f} KB)")
        details.append("")
        
        details.append("SEGMENTS:")
        details.append("-" * 40)
        for i, (addr, size) in enumerate(segments):
            details.append(f"  [{i}] Address: 0x{addr:08X}")
            details.append(f"      Size:    {size} bytes ({size/1024:.2f} KB)")
            details.append(f"      End:     0x{addr + size - 1:08X}")
            details.append("")
        
        details.append("SECTORS TO BE USED:")
        details.append("-" * 40)
        for sector in sectors:
            if sector in SECTOR_INFO:
                info = SECTOR_INFO[sector]
                size_kb = info["size"] // 1024
                marker = "⚠️ BOOTLOADER" if is_bootloader_sector(sector) else "✓ Application"
                details.append(f"  Sector {sector}: 0x{info['start']:08X} - 0x{info['end']:08X}")
                details.append(f"           Size: {size_kb} KB | {marker}")
                details.append("")
        
        bootloader_sectors = [s for s in sectors if is_bootloader_sector(s)]
        if bootloader_sectors:
            details.append("⚠️ WARNING: Firmware overlaps with bootloader area!")
            details.append(f"   Bootloader sectors: {bootloader_sectors}")
            details.append("   This may brick your device!")
        
        details.append("=" * 60)
        
        self.sector_details_text.setText("\n".join(details))
        
        # Store for activation
        self._firmware_size = raw_size
        self._start_address = start_addr
        self._sectors_bitmap = 0
        for s in sectors:
            self._sectors_bitmap |= (1 << s)
        
        self.activate_btn.setEnabled(True)
        self.flash_btn.setEnabled(True)
        self.reload_btn.setEnabled(self._is_binary_file)
    
    def clear_firmware_info(self):
        """Clear firmware info"""
        self.firmware_path_edit.clear()
        self.file_name_label.setText("--")
        self.file_type_label.setText("--")
        self.raw_size_label.setText("--")
        self.start_addr_label.setText("--")
        self.end_addr_label.setText("--")
        self.entry_point_label.setText("--")
        self.segments_label.setText("--")
        self.sectors_label.setText("--")
        self.sector_details_text.clear()
        self.flash_btn.setEnabled(False)
        self.reload_btn.setEnabled(False)
        self._current_file_path = ""
        self._set_base_address_visible(False)
        
        self._firmware_size = 0
        self._sectors_bitmap = 0
        self._start_address = 0
        self.activate_btn.setEnabled(False)
    
    def get_auto_activate_enabled(self) -> bool:
        """Get auto-activate checkbox state"""
        return self.auto_activate_cb.isChecked()
    
    def set_enabled(self, enabled: bool):
        """Enable/disable all controls"""
        self.get_version_btn.setEnabled(enabled)
        self.get_chip_id_btn.setEnabled(enabled)
        self.sector_combo.setEnabled(enabled)
        self.erase_sector_btn.setEnabled(enabled)
        self.mass_erase_confirm_cb.setEnabled(enabled)
        self.mass_erase_btn.setEnabled(enabled and self.mass_erase_confirm_cb.isChecked())
        self.browse_btn.setEnabled(enabled)
        self.flash_btn.setEnabled(enabled and bool(self.firmware_path_edit.text()))
        self.verify_cb.setEnabled(enabled)
        self.auto_erase_cb.setEnabled(enabled)
        self.auto_activate_cb.setEnabled(enabled)
        self.base_addr_edit.setEnabled(enabled and self._is_binary_file)
        self.reload_btn.setEnabled(enabled and self._is_binary_file and bool(self._current_file_path))
        self.read_address_edit.setEnabled(enabled)
        self.read_length_spin.setEnabled(enabled)
        self.read_memory_btn.setEnabled(enabled)
        self.jump_address_edit.setEnabled(enabled)
        self.jump_btn.setEnabled(enabled)
        self.enter_bootloader_btn.setEnabled(enabled)  # CHANGED: was reset_btn
        self.activate_btn.setEnabled(enabled and hasattr(self, '_firmware_size') and self._firmware_size > 0)
    
    def set_progress(self, value: int):
        """Set progress bar value (0-100)"""
        self.progress_bar.setValue(value)
    
    def set_status(self, status: str):
        """Set status text"""
        self.status_label.setText(status)
    
    def get_firmware_path(self) -> str:
        """Get selected firmware path"""
        return self.firmware_path_edit.text()
    
    def get_base_address(self) -> int:
        """Get base address for binary files"""
        addr = self._parse_address(self.base_addr_edit.text())
        return addr if addr is not None else APP_START
    
    def get_verify_enabled(self) -> bool:
        """Get verify checkbox state"""
        return self.verify_cb.isChecked()
    
    def get_auto_erase_enabled(self) -> bool:
        """Get auto-erase checkbox state"""
        return self.auto_erase_cb.isChecked()