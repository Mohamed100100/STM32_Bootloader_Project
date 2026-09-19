"""
CRC Calculations - STM32 Hardware Compatible
"""


def calculate_crc32_stm32(data: bytes) -> int:
    """
    Calculate CRC-32 compatible with STM32 hardware CRC peripheral.
    
    STM32 CRC Parameters:
    - Polynomial: 0x4C11DB7
    - Initial Value: 0xFFFFFFFF
    - Input: 32-bit words (little-endian)
    - No input reflection
    - No output reflection
    - No final XOR
    
    Args:
        data: Input data bytes
    
    Returns:
        CRC-32 value (32-bit unsigned)
    """
    CRC32_POLYNOMIAL = 0x04C11DB7
    CRC32_INITIAL = 0xFFFFFFFF
    
    crc = CRC32_INITIAL
    
    # Pad data to multiple of 4 bytes with 0xFF
    padded_data = bytearray(data)
    while len(padded_data) % 4 != 0:
        padded_data.append(0xFF)
    
    # Process data as 32-bit words (little-endian)
    for i in range(0, len(padded_data), 4):
        # Pack 4 bytes into a 32-bit word (little-endian)
        word = (padded_data[i] |
                (padded_data[i + 1] << 8) |
                (padded_data[i + 2] << 16) |
                (padded_data[i + 3] << 24))
        
        # XOR word into CRC
        crc ^= word
        
        # Process 32 bits
        for _ in range(32):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ CRC32_POLYNOMIAL) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    
    return crc


def calculate_crc32(data: bytes) -> int:
    """
    Calculate standard CRC32 (for compatibility)
    
    Args:
        data: Input data bytes
    
    Returns:
        CRC32 value
    """
    import binascii
    return binascii.crc32(data) & 0xFFFFFFFF


# Alias for backwards compatibility
calculate_crc16 = None  # Removed - use calculate_crc32_stm32 instead