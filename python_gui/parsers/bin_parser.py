"""
Binary File Parser - Dynamic Base Address
"""

from pathlib import Path
from typing import Optional, Tuple, Dict
import struct

from .base_parser import BaseParser, FirmwareImage, MemorySegment


class BinaryParser(BaseParser):
    """Parser for raw binary files (.bin)"""
    
    SUPPORTED_EXTENSIONS = ['.bin']
    
    # Default base address (can be overridden)
    DEFAULT_BASE_ADDRESS = 0x08008000
    
    def __init__(self, file_path: str, base_address: int = None):
        """
        Initialize binary parser
        
        Args:
            file_path: Path to binary file
            base_address: Base address for loading (default: 0x08008000)
                         If None, uses DEFAULT_BASE_ADDRESS
        """
        super().__init__(file_path)
        self.base_address = base_address if base_address is not None else self.DEFAULT_BASE_ADDRESS
    
    def validate(self) -> Tuple[bool, str]:
        """Validate binary file"""
        path = Path(self.file_path)
        
        if not path.exists():
            return False, "File does not exist"
        
        if not path.is_file():
            return False, "Not a regular file"
        
        if path.stat().st_size == 0:
            return False, "File is empty"
        
        # Check if size is reasonable (not too large)
        max_size = 512 * 1024  # 512 KB max
        if path.stat().st_size > max_size:
            return False, f"File too large (max {max_size} bytes)"
        
        return True, "Valid binary file"
    
    def parse(self) -> Optional[FirmwareImage]:
        """Parse binary file"""
        try:
            # Validate first
            is_valid, error_msg = self.validate()
            if not is_valid:
                self.logger.error(f"Validation failed: {error_msg}")
                return None
            
            # Read entire file
            with open(self.file_path, 'rb') as f:
                data = f.read()
            
            # Create single segment at base address
            segment = MemorySegment(address=self.base_address, data=data)
            
            # For binary files, we DON'T extract entry point from the vector table
            # because:
            # 1. The binary might have been linked for a different base address
            # 2. The entry point in the binary is an absolute address, not relative
            # 3. If we load at a different address, the embedded entry point is wrong
            #
            # We'll set entry_point to None to indicate it's not reliably known
            
            entry_point = None
            embedded_entry = None
            
            # Optionally extract what's in the vector table for reference
            if len(data) >= 8:
                embedded_entry = struct.unpack('<I', data[4:8])[0]
                self.logger.info(
                    f"Binary vector table entry (at offset 4): 0x{embedded_entry:08X}"
                )
                self.logger.info(
                    f"Note: This is only valid if binary was linked for base address 0x{self.base_address:08X}"
                )
            
            # Create firmware image
            firmware = FirmwareImage(
                segments=[segment],
                entry_point=entry_point,  # None - not reliably known for binary
                metadata={
                    'file_type': 'binary',
                    'base_address': self.base_address,
                    'file_size': len(data),
                    'embedded_vector_entry': embedded_entry,  # For reference
                    'note': 'Entry point not extracted - binary has no address metadata'
                }
            )
            
            self.logger.info(f"Parsed binary: {len(data)} bytes at 0x{self.base_address:08X}")
            
            return firmware
            
        except Exception as e:
            self.logger.error(f"Failed to parse binary file: {e}")
            return None
    
    def get_info(self) -> Dict[str, any]:
        """Get binary file information"""
        info = super().get_info()
        info.update({
            'base_address': f"0x{self.base_address:08X}",
            'format': 'Raw Binary',
            'note': 'Binary files have no embedded address information'
        })
        return info