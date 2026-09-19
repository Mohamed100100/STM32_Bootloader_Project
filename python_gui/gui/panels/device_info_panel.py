"""
Device Info Panel - Display device information
"""

from PyQt5.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QPushButton
)
from PyQt5.QtCore import pyqtSignal


class DeviceInfoPanel(QGroupBox):
    """Device information display"""
    
    get_info_clicked = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__("Device Information", parent)
        self.init_ui()
    
    def init_ui(self):
        layout = QHBoxLayout(self)
        
        self.version_label = QLabel("Version: --")
        layout.addWidget(self.version_label)
        
        self.chip_id_label = QLabel("Chip ID: --")
        layout.addWidget(self.chip_id_label)
        
        self.get_info_btn = QPushButton("📋 Get Info")
        self.get_info_btn.clicked.connect(self.get_info_clicked.emit)
        layout.addWidget(self.get_info_btn)
        
        layout.addStretch()
    
    def set_version(self, version: str):
        self.version_label.setText(f"Version: {version}")
    
    def set_chip_id(self, chip_id: str):
        self.chip_id_label.setText(f"Chip ID: {chip_id}")
    
    def clear(self):
        self.version_label.setText("Version: --")
        self.chip_id_label.setText("Chip ID: --")
    
    def set_enabled(self, enabled: bool):
        self.get_info_btn.setEnabled(enabled)