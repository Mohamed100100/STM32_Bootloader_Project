"""
Bootloader Communication Protocol

Packet Format:
┌──────┬──────┬────────┬─────────┬──────┐
│ SOF  │ CMD  │ LENGTH │  DATA   │ CRC  │
├──────┼──────┼────────┼─────────┼──────┤
│ 1B   │ 1B   │  2B    │  0-256B │  4B  │
└──────┴──────┴────────┴─────────┴──────┘

LENGTH: Big-endian (HIGH byte first)
CRC: Big-endian (MSB first)
CRC Calculation: Little-endian word packing (STM32 native)
"""

import struct
from enum import IntEnum
from typing import Tuple
import logging

logger = logging.getLogger(__name__)

# Protocol Constants
SOF = 0xAA
ACK = 0x79
NACK = 0x1F

MAX_DATA_SIZE = 256
CRC_SIZE = 4
MIN_PACKET_SIZE = 8
HEADER_SIZE = 4

# Timeouts (seconds)
TIMEOUT_DEFAULT = 1.0
TIMEOUT_ERASE = 30.0
TIMEOUT_MASS_ERASE = 60.0


class BootloaderCommand(IntEnum):
    CMD_GET_VERSION         = 0x01
    CMD_GET_CHIP_ID         = 0x02
    CMD_GET_COMMANDS        = 0x03
    CMD_READ_MEMORY         = 0x11
    CMD_WRITE_MEMORY        = 0x21
    CMD_ERASE_SECTOR        = 0x43
    CMD_MASS_ERASE          = 0x44
    CMD_JUMP_TO_APP         = 0x51
    CMD_RESET               = 0x52
    CMD_SET_WRITE_PROTECT   = 0x53
    CMD_CLEAR_WRITE_PROTECT = 0x54
    CMD_FLASH_START         = 0x61
    CMD_FLASH_DATA          = 0x62
    CMD_FLASH_END           = 0x63
    CMD_FLASH_VERIFY        = 0x64
    CMD_ACTIVATE_APP        = 0x65    


class BootloaderError(IntEnum):
    ERR_OK                  = 0x00
    ERR_UNKNOWN_CMD         = 0x01
    ERR_INVALID_LENGTH      = 0x02
    ERR_INVALID_CRC         = 0x03
    ERR_INVALID_ADDRESS     = 0x04
    ERR_FLASH_ERASE         = 0x05
    ERR_FLASH_WRITE         = 0x06
    ERR_FLASH_READ          = 0x07
    ERR_PROTECTION          = 0x08
    ERR_VERIFY              = 0x09
    ERR_TIMEOUT             = 0x0A
    ERR_INVALID_SECTOR      = 0x0B
    ERR_SEQUENCE            = 0x0C


ERROR_MESSAGES = {
    BootloaderError.ERR_OK:              "Success",
    BootloaderError.ERR_UNKNOWN_CMD:     "Unknown command",
    BootloaderError.ERR_INVALID_LENGTH:  "Invalid data length",
    BootloaderError.ERR_INVALID_CRC:     "CRC checksum error",
    BootloaderError.ERR_INVALID_ADDRESS: "Invalid memory address",
    BootloaderError.ERR_FLASH_ERASE:     "Flash erase failed",
    BootloaderError.ERR_FLASH_WRITE:     "Flash write failed",
    BootloaderError.ERR_FLASH_READ:      "Flash read failed",
    BootloaderError.ERR_PROTECTION:      "Memory is write protected",
    BootloaderError.ERR_VERIFY:          "Data verification failed",
    BootloaderError.ERR_TIMEOUT:         "Operation timeout",
    BootloaderError.ERR_INVALID_SECTOR:  "Invalid sector number",
    BootloaderError.ERR_SEQUENCE:        "Invalid command sequence",
}


def get_error_message(error_code: int) -> str:
    """Get human-readable error message"""
    return ERROR_MESSAGES.get(error_code, f"Unknown error (0x{error_code:02X})")


def calculate_crc32_stm32(data: bytes) -> int:
    """
    Calculate CRC-32 compatible with STM32 hardware.
    Uses LITTLE-ENDIAN word packing (STM32 native byte order).
    """
    CRC32_POLYNOMIAL = 0x04C11DB7
    crc = 0xFFFFFFFF
    
    # Pad to multiple of 4 bytes
    padded = bytearray(data)
    while len(padded) % 4 != 0:
        padded.append(0xFF)
    
    # Process as LITTLE-ENDIAN 32-bit words
    for i in range(0, len(padded), 4):
        word = (padded[i] |
                (padded[i + 1] << 8) |
                (padded[i + 2] << 16) |
                (padded[i + 3] << 24))
        
        crc ^= word
        
        for _ in range(32):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ CRC32_POLYNOMIAL) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    
    return crc


def pack_length_big_endian(length: int) -> bytes:
    """Pack 16-bit length as big-endian (HIGH byte first)"""
    return bytes([(length >> 8) & 0xFF, length & 0xFF])


def unpack_length_big_endian(data: bytes) -> int:
    """Unpack 16-bit length from big-endian bytes"""
    return (data[0] << 8) | data[1]


def pack_crc_big_endian(crc: int) -> bytes:
    """Pack 32-bit CRC as big-endian (MSB first)"""
    return bytes([
        (crc >> 24) & 0xFF,
        (crc >> 16) & 0xFF,
        (crc >> 8) & 0xFF,
        crc & 0xFF,
    ])


def unpack_crc_big_endian(data: bytes) -> int:
    """Unpack 32-bit CRC from big-endian bytes"""
    return (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]


def pack_address_big_endian(address: int) -> bytes:
    """Pack 32-bit address as big-endian (MSB first)"""
    return bytes([
        (address >> 24) & 0xFF,
        (address >> 16) & 0xFF,
        (address >> 8) & 0xFF,
        address & 0xFF,
    ])


def create_packet(cmd: int, data: bytes = b'') -> bytes:
    """Create a bootloader packet."""
    if len(data) > MAX_DATA_SIZE:
        raise ValueError(f"Data too long: {len(data)} > {MAX_DATA_SIZE}")
    
    # Build packet
    packet = bytearray()
    packet.append(SOF)
    packet.append(cmd)
    packet.extend(pack_length_big_endian(len(data)))
    packet.extend(data)
    
    # Calculate and append CRC
    crc = calculate_crc32_stm32(bytes(packet))
    packet.extend(pack_crc_big_endian(crc))
    
    logger.debug(f"Created packet: CMD=0x{cmd:02X}, LEN={len(data)}, CRC=0x{crc:08X}")
    logger.debug(f"Packet: {' '.join(f'{b:02X}' for b in packet)}")
    
    return bytes(packet)


def parse_response(data: bytes) -> Tuple[bool, int, bytes]:
    """Parse bootloader response packet."""
    logger.debug(f"Parsing response ({len(data)} bytes): {' '.join(f'{b:02X}' for b in data)}")
    
    if len(data) < MIN_PACKET_SIZE:
        logger.warning(f"Response too short: {len(data)} bytes")
        return False, BootloaderError.ERR_INVALID_LENGTH, b''
    
    sof = data[0]
    cmd = data[1]
    length = unpack_length_big_endian(data[2:4])
    
    logger.debug(f"Header: SOF=0x{sof:02X}, CMD=0x{cmd:02X}, LEN={length}")
    
    if sof != SOF:
        logger.warning(f"Invalid SOF: 0x{sof:02X}")
        return False, BootloaderError.ERR_UNKNOWN_CMD, b''
    
    expected_len = HEADER_SIZE + length + CRC_SIZE
    if len(data) < expected_len:
        logger.warning(f"Incomplete: {len(data)} < {expected_len}")
        return False, BootloaderError.ERR_INVALID_LENGTH, b''
    
    payload = data[HEADER_SIZE:HEADER_SIZE + length]
    crc_offset = HEADER_SIZE + length
    received_crc = unpack_crc_big_endian(data[crc_offset:crc_offset + CRC_SIZE])
    
    calculated_crc = calculate_crc32_stm32(data[:HEADER_SIZE + length])
    
    logger.debug(f"CRC: received=0x{received_crc:08X}, calculated=0x{calculated_crc:08X}")
    
    if received_crc != calculated_crc:
        logger.warning("CRC mismatch!")
        return False, BootloaderError.ERR_INVALID_CRC, b''
    
    if cmd == ACK:
        error_code = payload[0] if payload else BootloaderError.ERR_OK
        response_data = payload[1:] if len(payload) > 1 else b''
        logger.debug(f"ACK: err=0x{error_code:02X}, data={len(response_data)} bytes")
        return True, error_code, response_data
    
    elif cmd == NACK:
        error_code = payload[0] if payload else BootloaderError.ERR_UNKNOWN_CMD
        logger.debug(f"NACK: err=0x{error_code:02X}")
        return False, error_code, b''
    
    return True, BootloaderError.ERR_OK, payload


# =============================================================================
# Memory Map - STM32F411 (Sectors 0-5 only, removed 6-7)
# =============================================================================
FLASH_BASE = 0x08000000
FLASH_SIZE = 384 * 1024  # 384 KB (Sectors 0-5)
RAM_BASE = 0x20000000
RAM_SIZE = 128 * 1024

BOOTLOADER_START = 0x08000000
BOOTLOADER_SIZE = 32 * 1024  # 32 KB (Sectors 0-1)
APP_START = 0x08008000
APP_SIZE = 352 * 1024  # 352 KB (Sectors 2-5)

# Sector information: (sector_number, start_address, size, end_address)
# Only sectors 0-5 are available
FLASH_SECTORS = [
    (0, 0x08000000, 16 * 1024,  0x08003FFF),   # Sector 0: 16 KB  (Bootloader)
    (1, 0x08004000, 16 * 1024,  0x08007FFF),   # Sector 1: 16 KB  (Bootloader)
    (2, 0x08008000, 16 * 1024,  0x0800BFFF),   # Sector 2: 16 KB  (Application)
    (3, 0x0800C000, 16 * 1024,  0x0800FFFF),   # Sector 3: 16 KB  (Application)
    (4, 0x08010000, 64 * 1024,  0x0801FFFF),   # Sector 4: 64 KB  (Application)
    (5, 0x08020000, 128 * 1024, 0x0803FFFF),   # Sector 5: 128 KB (Application)
]

# Sector info for display (only sectors 0-5)
SECTOR_INFO = {
    0: {"start": 0x08000000, "end": 0x08003FFF, "size": 16 * 1024,  "name": "Bootloader"},
    1: {"start": 0x08004000, "end": 0x08007FFF, "size": 16 * 1024,  "name": "Bootloader"},
    2: {"start": 0x08008000, "end": 0x0800BFFF, "size": 16 * 1024,  "name": "Application"},
    3: {"start": 0x0800C000, "end": 0x0800FFFF, "size": 16 * 1024,  "name": "Application"},
    4: {"start": 0x08010000, "end": 0x0801FFFF, "size": 64 * 1024,  "name": "Application"},
    5: {"start": 0x08020000, "end": 0x0803FFFF, "size": 128 * 1024, "name": "Application"},
}

# Valid sector numbers
VALID_SECTORS = [0, 1, 2, 3, 4, 5]
BOOTLOADER_SECTORS = [0, 1]
APPLICATION_SECTORS = [2, 3, 4, 5]


def get_sector_for_address(address: int) -> int:
    """Get sector number for given address"""
    for sector_num, start_addr, size, end_addr in FLASH_SECTORS:
        if start_addr <= address <= end_addr:
            return sector_num
    return -1


def get_sectors_for_range(start_addr: int, end_addr: int) -> list:
    """Get list of sectors covering address range"""
    sectors = []
    for sector_num, sector_start, size, sector_end in FLASH_SECTORS:
        if sector_start < end_addr and (sector_start + size) > start_addr:
            sectors.append(sector_num)
    return sectors


def get_sector_info_string(sector: int) -> str:
    """Get formatted sector info string"""
    if sector in SECTOR_INFO:
        info = SECTOR_INFO[sector]
        size_kb = info["size"] // 1024
        return f"Sector {sector}: 0x{info['start']:08X} - 0x{info['end']:08X} ({size_kb}KB) [{info['name']}]"
    return f"Sector {sector}: Invalid/Unknown"


def is_valid_sector(sector: int) -> bool:
    """Check if sector number is valid (0-5)"""
    return sector in VALID_SECTORS


def is_bootloader_sector(sector: int) -> bool:
    """Check if sector is part of bootloader area"""
    return sector in BOOTLOADER_SECTORS


def is_application_sector(sector: int) -> bool:
    """Check if sector is part of application area"""
    return sector in APPLICATION_SECTORS