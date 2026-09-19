#!/usr/bin/env python3
"""
STM32 Bootloader Flash Tool - Main Entry Point
"""

import sys
import logging
from pathlib import Path

from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QIcon

from gui.main_window import MainWindow
from utils.logger import setup_logging


def main():
    """Application entry point"""
    
    # Setup logging
    setup_logging(level=logging.DEBUG)
    logger = logging.getLogger(__name__)
    logger.info("Starting STM32 Bootloader Flash Tool")
    
    # Create application
    app = QApplication(sys.argv)
    app.setApplicationName("STM32 Bootloader Flash Tool")
    app.setApplicationVersion("1.0.0")
    
    # Set application icon (if exists)
    icon_path = Path(__file__).parent / "resources" / "icons" / "app_icon.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    
    # Create and show main window
    window = MainWindow()
    window.show()
    
    # Run event loop
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()