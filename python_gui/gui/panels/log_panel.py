"""
Log Panel - Message log display
"""

from datetime import datetime
from PyQt5.QtWidgets import (
    QGroupBox, QVBoxLayout, QHBoxLayout,
    QTextEdit, QPushButton
)
from PyQt5.QtGui import QFont, QTextCursor, QColor
from PyQt5.QtCore import Qt


class LogPanel(QGroupBox):
    """Message log display"""
    
    def __init__(self, parent=None):
        super().__init__("Log", parent)
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Log text area
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        self.log_text.setMinimumHeight(150)
        layout.addWidget(self.log_text)
        
        # Buttons row
        buttons_row = QHBoxLayout()
        
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear)
        buttons_row.addWidget(self.clear_btn)
        
        self.save_btn = QPushButton("Save...")
        self.save_btn.clicked.connect(self.save_log)
        buttons_row.addWidget(self.save_btn)
        
        buttons_row.addStretch()
        layout.addLayout(buttons_row)
    
    def log(self, message: str, level: str = "info"):
        """
        Add message to log
        
        Args:
            message: Log message
            level: Message level (info, success, warning, error)
        """
        # Timestamp
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        # Color based on level
        colors = {
            "info": "#000000",
            "success": "#008000",
            "warning": "#FF8C00",
            "error": "#FF0000",
        }
        color = colors.get(level, "#000000")
        
        # Format message
        html = f'<span style="color: #808080;">[{timestamp}]</span> '
        html += f'<span style="color: {color};">{message}</span><br>'
        
        # Append to log
        self.log_text.moveCursor(QTextCursor.End)
        self.log_text.insertHtml(html)
        self.log_text.moveCursor(QTextCursor.End)
    
    def clear(self):
        """Clear log"""
        self.log_text.clear()
    
    def save_log(self):
        """Save log to file"""
        from PyQt5.QtWidgets import QFileDialog
        
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Log",
            f"bootloader_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
            "Text Files (*.txt);;All Files (*.*)"
        )
        
        if file_path:
            with open(file_path, 'w') as f:
                f.write(self.log_text.toPlainText())