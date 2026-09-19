"""
Bootloader Communication Package
"""

from .protocol import BootloaderCommand, BootloaderError, create_packet, parse_response
from .uart_handler import UARTHandler
from .exceptions import BootloaderException, CommunicationError, TimeoutError
from .app_commands import (
    AppCommandsHandler,
    APP_CMD_ENTER_BOOTLOADER,
    BOOTLOADER_ENTRY_MARKER,
    BOOTLOADER_MARKER_ADDRESS
)

__all__ = [
    'BootloaderCommand',
    'BootloaderError',
    'create_packet',
    'parse_response',
    'UARTHandler',
    'BootloaderException',
    'CommunicationError',
    'TimeoutError',
    'AppCommandsHandler',
    'APP_CMD_ENTER_BOOTLOADER',
    'BOOTLOADER_ENTRY_MARKER',
    'BOOTLOADER_MARKER_ADDRESS',
]