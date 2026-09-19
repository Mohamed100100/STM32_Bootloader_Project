"""
Intel HEX File Parser - Fixed Version
"""

from pathlib import Path
from typing import Optional, Tuple, Dict, List
import logging

from .base_parser import BaseParser, FirmwareImage, MemorySegment

logger = logging.getLogger(__name__)


class IntelHexParser(BaseParser):
    """Parser for Intel HEX files (.hex, .ihex)"""
    
    SUPPORTED_EXTENSIONS = ['.hex', '.ihex']
    
    # Intel HEX record types
    RECORD_DATA = 0x00                      # Data record
    RECORD_EOF = 0x01                       # End of file
    RECORD_EXTENDED_SEGMENT_ADDR = 0x02     # Extended segment address
    RECORD_START_SEGMENT_ADDR = 0x03        # Start segment address (CS:IP)
    RECORD_EXTENDED_LINEAR_ADDR = 0x04      # Extended linear address
    RECORD_START_LINEAR_ADDR = 0x05         # Start linear address (EIP)
    
    def __init__(self, file_path: str):
        super().__init__(file_path)
        self.records: List[Dict] = []
    
    def validate(self) -> Tuple[bool, str]:
        """Validate Intel HEX file format"""
        path = Path(self.file_path)
        
        if not path.exists():
            return False, "File does not exist"
        
        if not path.is_file():
            return False, "Not a regular file"
        
        try:
            with open(self.file_path, 'r') as f:
                lines = f.readlines()
            
            if not lines:
                return False, "File is empty"
            
            # Check format
            for i, line in enumerate(lines):
                line = line.strip()
                if not line:
                    continue
                    
                if not line.startswith(':'):
                    return False, f"Invalid format at line {i+1}: must start with ':'"
                
                # Check hex characters only
                hex_part = line[1:]
                if not all(c in '0123456789ABCDEFabcdef' for c in hex_part):
                    return False, f"Invalid hex characters at line {i+1}"
            
            return True, "Valid Intel HEX file"
            
        except Exception as e:
            return False, f"Validation error: {str(e)}"
    
    def _parse_record(self, line: str, line_number: int) -> Optional[Dict]:
        """
        Parse a single Intel HEX record
        
        Record format: :LLAAAATT[DD...]CC
            LL   = Byte count (1 byte)
            AAAA = Address (2 bytes)
            TT   = Record type (1 byte)
            DD   = Data (LL bytes)
            CC   = Checksum (1 byte)
        """
        line = line.strip()
        
        if not line or not line.startswith(':'):
            return None
        
        try:
            hex_data = line[1:]
            
            # Minimum length check: LL(2) + AAAA(4) + TT(2) + CC(2) = 10
            if len(hex_data) < 10:
                self.logger.warning(f"Line {line_number}: Record too short")
                return None
            
            # Parse fields
            byte_count = int(hex_data[0:2], 16)
            address = int(hex_data[2:6], 16)
            record_type = int(hex_data[6:8], 16)
            
            # Expected length: header(8) + data(byte_count*2) + checksum(2)
            expected_length = 8 + (byte_count * 2) + 2
            if len(hex_data) < expected_length:
                self.logger.warning(f"Line {line_number}: Incomplete data")
                return None
            
            # Extract data bytes
            data_hex = hex_data[8:8 + byte_count * 2]
            data = bytes.fromhex(data_hex) if data_hex else b''
            
            # Extract checksum
            checksum_pos = 8 + byte_count * 2
            checksum = int(hex_data[checksum_pos:checksum_pos + 2], 16)
            
            # Verify checksum
            # Sum of all bytes (including checksum) should be 0x00 (mod 256)
            calc_sum = byte_count
            calc_sum += (address >> 8) & 0xFF
            calc_sum += address & 0xFF
            calc_sum += record_type
            calc_sum += sum(data)
            calc_sum += checksum
            
            if (calc_sum & 0xFF) != 0:
                self.logger.warning(f"Line {line_number}: Checksum error")
                return None
            
            return {
                'byte_count': byte_count,
                'address': address,
                'type': record_type,
                'data': data,
                'line': line_number
            }
            
        except Exception as e:
            self.logger.warning(f"Line {line_number}: Parse error - {e}")
            return None
    
    def parse(self) -> Optional[FirmwareImage]:
        """Parse Intel HEX file"""
        try:
            # Validate first
            is_valid, error_msg = self.validate()
            if not is_valid:
                self.logger.error(f"Validation failed: {error_msg}")
                return None
            
            # Read file
            with open(self.file_path, 'r') as f:
                lines = f.readlines()
            
            # Parse all records
            self.records = []
            for i, line in enumerate(lines, 1):
                line = line.strip()
                if line:
                    record = self._parse_record(line, i)
                    if record:
                        self.records.append(record)
            
            if not self.records:
                self.logger.error("No valid records found")
                return None
            
            # Process records to build memory map
            # Use a dictionary to collect all data: {address: byte_value}
            memory_map: Dict[int, int] = {}
            extended_address = 0
            entry_point = None
            
            for record in self.records:
                rec_type = record['type']
                
                if rec_type == self.RECORD_DATA:
                    # Data record - add bytes to memory map
                    base_addr = extended_address + record['address']
                    for i, byte in enumerate(record['data']):
                        memory_map[base_addr + i] = byte
                
                elif rec_type == self.RECORD_EOF:
                    # End of file
                    break
                
                elif rec_type == self.RECORD_EXTENDED_LINEAR_ADDR:
                    # Extended linear address (upper 16 bits)
                    if len(record['data']) >= 2:
                        extended_address = (record['data'][0] << 24) | (record['data'][1] << 16)
                        self.logger.debug(f"Extended address: 0x{extended_address:08X}")
                
                elif rec_type == self.RECORD_EXTENDED_SEGMENT_ADDR:
                    # Extended segment address (shifted left 4 bits)
                    if len(record['data']) >= 2:
                        extended_address = ((record['data'][0] << 8) | record['data'][1]) << 4
                        self.logger.debug(f"Segment address: 0x{extended_address:08X}")
                
                elif rec_type == self.RECORD_START_LINEAR_ADDR:
                    # Start address (entry point)
                    if len(record['data']) >= 4:
                        entry_point = (
                            (record['data'][0] << 24) |
                            (record['data'][1] << 16) |
                            (record['data'][2] << 8) |
                            record['data'][3]
                        )
                        self.logger.debug(f"Entry point: 0x{entry_point:08X}")
                
                elif rec_type == self.RECORD_START_SEGMENT_ADDR:
                    # Start segment address (CS:IP) - convert to linear
                    if len(record['data']) >= 4:
                        cs = (record['data'][0] << 8) | record['data'][1]
                        ip = (record['data'][2] << 8) | record['data'][3]
                        entry_point = (cs << 4) + ip
                        self.logger.debug(f"Entry point (CS:IP): 0x{entry_point:08X}")
            
            if not memory_map:
                self.logger.error("No data found in HEX file")
                return None
            
            # Convert memory map to contiguous segments
            segments = self._memory_map_to_segments(memory_map)
            
            # Create firmware image
            firmware = FirmwareImage(
                segments=segments,
                entry_point=entry_point,
                metadata={
                    'file_type': 'intel_hex',
                    'record_count': len(self.records),
                    'total_addresses': len(memory_map)
                }
            )
            
            self.logger.info(
                f"Parsed Intel HEX: {firmware.total_size} bytes in "
                f"{len(firmware.segments)} segment(s)"
            )
            
            if entry_point:
                self.logger.info(f"Entry point: 0x{entry_point:08X}")
            
            return firmware
            
        except Exception as e:
            self.logger.error(f"Failed to parse Intel HEX file: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _memory_map_to_segments(self, memory_map: Dict[int, int]) -> List[MemorySegment]:
        """
        Convert memory map (address -> byte) to contiguous segments
        
        Args:
            memory_map: Dictionary mapping addresses to byte values
        
        Returns:
            List of MemorySegment objects
        """
        if not memory_map:
            return []
        
        # Sort addresses
        sorted_addresses = sorted(memory_map.keys())
        
        segments = []
        current_start = sorted_addresses[0]
        current_data = bytearray()
        expected_next = current_start
        
        for addr in sorted_addresses:
            if addr == expected_next:
                # Contiguous - add to current segment
                current_data.append(memory_map[addr])
                expected_next = addr + 1
            else:
                # Gap found - save current segment and start new one
                if current_data:
                    segments.append(MemorySegment(
                        address=current_start,
                        data=bytes(current_data)
                    ))
                
                # Start new segment
                current_start = addr
                current_data = bytearray([memory_map[addr]])
                expected_next = addr + 1
        
        # Don't forget the last segment
        if current_data:
            segments.append(MemorySegment(
                address=current_start,
                data=bytes(current_data)
            ))
        
        self.logger.debug(f"Created {len(segments)} segment(s) from memory map")
        for i, seg in enumerate(segments):
            self.logger.debug(f"  Segment {i}: 0x{seg.address:08X}, {len(seg.data)} bytes")
        
        return segments
    
    def get_info(self) -> Dict:
        """Get Intel HEX file information"""
        info = super().get_info()
        info.update({
            'format': 'Intel HEX',
            'records': len(self.records) if self.records else 0
        })
        return info