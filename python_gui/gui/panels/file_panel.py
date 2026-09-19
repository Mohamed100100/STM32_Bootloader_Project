"""
File Panel - Firmware file selection
"""

from PyQt5.QtWidgets import (
    QGroupBox, QHBoxLayout, QVBoxLayout, QLabel,
    QLineEdit, QPushButton, QFileDialog
)
from PyQt5.QtCore import pyqtSignal
from typing import Optional


class FilePanel(QGroupBox):
    """Firmware file selection"""
    
    file_selected = pyqtSignal(str)
    
    def __init__(self, parent=None):
        super().__init__("Firmware File", parent)
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # File selection row
        file_row = QHBoxLayout()
        
        self.file_path_edit = QLineEdit()
        self.file_path_edit.setReadOnly(True)
        self.file_path_edit.setPlaceholderText("No file selected...")
        file_row.addWidget(self.file_path_edit)
        
        self.browse_btn = QPushButton("📁 Browse...")
        self.browse_btn.clicked.connect(self.on_browse)
        file_row.addWidget(self.browse_btn)
        
        layout.addLayout(file_row)
        
        # File info row
        info_row = QHBoxLayout()
        
        self.size_label = QLabel("Size: --")
        info_row.addWidget(self.size_label)
        
        self.segments_label = QLabel("Segments: --")
        info_row.addWidget(self.segments_label)
        
        self.entry_label = QLabel("Entry: --")
        info_row.addWidget(self.entry_label)
        
        info_row.addStretch()
        layout.addLayout(info_row)
    
    def on_browse(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Firmware File",
            "",
            "Firmware Files (*.bin *.hex *.elf);;Binary (*.bin);;Intel HEX (*.hex);;ELF (*.elf);;All Files (*.*)"
        )
        
        if file_path:
            self.file_path_edit.setText(file_path)
            self.file_selected.emit(file_path)
    
    def set_file_info(self, size: int, segments: int, entry_point: Optional[int]):
        """Display file information"""
        # Format size
        if size < 1024:
            size_str = f"{size} B"
        else:
            size_str = f"{size / 1024:.2f} KB"
        
        self.size_label.setText(f"Size: {size_str}")
        self.segments_label.setText(f"Segments: {segments}")
        
        if entry_point:
            self.entry_label.setText(f"Entry: 0x{entry_point:08X}")
        else:
            self.entry_label.setText("Entry: --")
    
    def clear_file_info(self):
        self.file_path_edit.clear()
        self.size_label.setText("Size: --")
        self.segments_label.setText("Segments: --")
        self.entry_label.setText("Entry: --")