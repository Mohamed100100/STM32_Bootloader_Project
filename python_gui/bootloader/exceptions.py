"""
Custom Exceptions for Bootloader Communication
"""

class BootloaderException(Exception):
    """Base exception for bootloader operations"""
    pass


class CommunicationError(BootloaderException):
    """Communication error with target"""
    pass


class TimeoutError(BootloaderException):
    """Operation timeout"""
    pass


class ProtocolError(BootloaderException):
    """Protocol error (invalid packet, CRC, etc.)"""
    pass


class FlashError(BootloaderException):
    """Flash operation error"""
    pass


class VerificationError(BootloaderException):
    """Data verification error"""
    pass


class ConnectionError(BootloaderException):
    """Serial port connection error"""
    pass