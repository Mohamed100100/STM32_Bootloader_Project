"""
Helper Functions
"""

def format_hex(value: int, width: int = 8) -> str:
    """Format integer as hex string"""
    return f"0x{value:0{width}X}"


def format_size(size: int) -> str:
    """Format size in bytes to human readable"""
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.2f} KB"
    else:
        return f"{size / (1024 * 1024):.2f} MB"


def chunks(data: bytes, size: int):
    """Split data into chunks"""
    for i in range(0, len(data), size):
        yield data[i:i + size]