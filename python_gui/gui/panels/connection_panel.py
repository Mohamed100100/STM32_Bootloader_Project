"""
Connection Panel - Serial port selection and connection
"""

from PyQt5.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QComboBox, QPushButton
)
from PyQt5.QtCore import pyqtSignal


class ConnectionPanel(QGroupBox):
    """Serial connection controls"""
    
    connect_clicked = pyqtSignal(str, int)  # port, baudrate
    disconnect_clicked = pyqtSignal()
    refresh_clicked = pyqtSignal()
    
    def __init__(self, parent=None):
        super().__init__("Connection", parent)
        self.init_ui()
    
    def init_ui(self):
        layout = QHBoxLayout(self)
        
        # Port selection
        layout.addWidget(QLabel("Port:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(150)
        layout.addWidget(self.port_combo)
        
        # Baud rate selection
        layout.addWidget(QLabel("Baud:"))
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"])
        self.baud_combo.setCurrentText("115200")
        layout.addWidget(self.baud_combo)
        
        # Buttons
        self.refresh_btn = QPushButton("🔄 Refresh")
        self.refresh_btn.clicked.connect(self.refresh_clicked.emit)
        layout.addWidget(self.refresh_btn)
        
        self.connect_btn = QPushButton("🔌 Connect")
        self.connect_btn.clicked.connect(self.on_connect_clicked)
        layout.addWidget(self.connect_btn)
        
        self.disconnect_btn = QPushButton("⛔ Disconnect")
        self.disconnect_btn.clicked.connect(self.disconnect_clicked.emit)
        self.disconnect_btn.setEnabled(False)
        layout.addWidget(self.disconnect_btn)
        
        layout.addStretch()
    
    def on_connect_clicked(self):
        port = self.port_combo.currentText()
        baudrate = int(self.baud_combo.currentText())
        if port:
            self.connect_clicked.emit(port, baudrate)
    
    def set_ports(self, ports: list):
        """Set available ports"""
        current = self.port_combo.currentText()
        self.port_combo.clear()
        self.port_combo.addItems(ports)
        
        # Restore selection if still available
        index = self.port_combo.findText(current)
        if index >= 0:
            self.port_combo.setCurrentIndex(index)
    
    def set_connected(self, connected: bool):
        """Update connection state"""
        self.port_combo.setEnabled(not connected)
        self.baud_combo.setEnabled(not connected)
        self.refresh_btn.setEnabled(not connected)
        self.connect_btn.setEnabled(not connected)
        self.disconnect_btn.setEnabled(connected)