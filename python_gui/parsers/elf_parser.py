"""
ELF File Parser - Handles Broken Program Headers
Extracts actual loadable data using section headers with LMA calculation
"""

from pathlib import Path
from typing import Optional, Tuple, Dict, List
import struct
import logging

from .base_parser import BaseParser, FirmwareImage, MemorySegment

logger = logging.getLogger(__name__)


class ELFParser(BaseParser):
    """Parser for ELF files - handles broken program headers"""
    
    SUPPORTED_EXTENSIONS = ['.elf', '.out', '.axf']
    
    ELF_MAGIC = b'\x7fELF'
    ELFCLASS32 = 1
    ELFDATA2LSB = 1
    
    # Section types
    SHT_PROGBITS = 1
    SHT_INIT_ARRAY = 14
    SHT_FINI_ARRAY = 15
    SHT_PREINIT_ARRAY = 16
    SHT_NOBITS = 8
    
    # Section flags
    SHF_ALLOC = 0x2
    SHF_WRITE = 0x1
    
    # Program header type
    PT_LOAD = 1
    
    # STM32 Memory regions
    FLASH_START = 0x08000000
    FLASH_END = 0x080FFFFF
    RAM_START = 0x20000000
    RAM_END = 0x2001FFFF
    
    # Sector information
    SECTOR_MAP = [
        (0, 0x08000000, 0x08003FFF, 16 * 1024),
        (1, 0x08004000, 0x08007FFF, 16 * 1024),
        (2, 0x08008000, 0x0800BFFF, 16 * 1024),
        (3, 0x0800C000, 0x0800FFFF, 16 * 1024),
        (4, 0x08010000, 0x0801FFFF, 64 * 1024),
        (5, 0x08020000, 0x0803FFFF, 128 * 1024),
        (6, 0x08040000, 0x0805FFFF, 128 * 1024),
        (7, 0x08060000, 0x0807FFFF, 128 * 1024),
    ]
    
    def __init__(self, file_path: str, debug: bool = True):
        super().__init__(file_path)
        self.debug = debug
        self.elf_data = None
    
    def _debug_print(self, message: str):
        if self.debug:
            print(f"[ELF] {message}")
    
    def _is_flash_address(self, address: int) -> bool:
        return self.FLASH_START <= address <= self.FLASH_END
    
    def _is_ram_address(self, address: int) -> bool:
        return self.RAM_START <= address <= self.RAM_END
    
    def _get_sectors_for_range(self, start_addr: int, end_addr: int) -> List[int]:
        sectors = []
        for sector_num, sector_start, sector_end, _ in self.SECTOR_MAP:
            if start_addr <= sector_end and end_addr > sector_start:
                sectors.append(sector_num)
        return sectors
    
    def validate(self) -> Tuple[bool, str]:
        path = Path(self.file_path)
        if not path.exists():
            return False, "File not found"
        try:
            with open(self.file_path, 'rb') as f:
                magic = f.read(4)
            if magic != self.ELF_MAGIC:
                return False, "Invalid ELF magic"
            return True, "Valid"
        except Exception as e:
            return False, str(e)
    
    def parse(self) -> Optional[FirmwareImage]:
        """Parse ELF - extract all loadable flash data"""
        
        self._debug_print("=" * 60)
        self._debug_print(f"Parsing: {self.file_path}")
        self._debug_print("=" * 60)
        
        valid, msg = self.validate()
        if not valid:
            self._debug_print(f"Validation failed: {msg}")
            return None
        
        try:
            with open(self.file_path, 'rb') as f:
                self.elf_data = f.read()
            
            self._debug_print(f"File size: {len(self.elf_data)} bytes")
            
            # Parse ELF header
            if len(self.elf_data) < 52:
                return None
            
            if self.elf_data[4] != self.ELFCLASS32:
                self._debug_print("Only 32-bit ELF supported")
                return None
            
            entry_point = struct.unpack('<I', self.elf_data[24:28])[0]
            ph_offset = struct.unpack('<I', self.elf_data[28:32])[0]
            ph_entry_size = struct.unpack('<H', self.elf_data[42:44])[0]
            ph_count = struct.unpack('<H', self.elf_data[44:46])[0]
            sh_offset = struct.unpack('<I', self.elf_data[32:36])[0]
            sh_entry_size = struct.unpack('<H', self.elf_data[46:48])[0]
            sh_count = struct.unpack('<H', self.elf_data[48:50])[0]
            sh_str_index = struct.unpack('<H', self.elf_data[50:52])[0]
            
            self._debug_print(f"Entry Point: 0x{entry_point:08X}")
            self._debug_print(f"Program Headers: {ph_count}")
            self._debug_print(f"Section Headers: {sh_count}")
            
            # Load string table
            str_table = self._load_string_table(sh_offset, sh_entry_size, sh_str_index)
            
            # Build section list with all info
            sections = self._parse_all_sections(sh_offset, sh_entry_size, sh_count, str_table)
            
            # Parse program headers to get LMA mapping
            ph_segments = self._parse_program_headers(ph_offset, ph_entry_size, ph_count)
            
            # Extract flash segments using both section and program header info
            segments = self._extract_flash_segments(sections, ph_segments)
            
            if not segments:
                self._debug_print("ERROR: No flash segments found!")
                return None
            
            # Sort and merge
            segments.sort(key=lambda s: s.address)
            segments = self._merge_segments(segments)
            
            # Calculate summary
            total_size = sum(len(seg.data) for seg in segments)
            min_addr = segments[0].address
            max_addr = segments[-1].address + len(segments[-1].data)
            sectors = self._get_sectors_for_range(min_addr, max_addr)
            
            # Print summary
            self._debug_print("")
            self._debug_print("=" * 60)
            self._debug_print("RESULT")
            self._debug_print("=" * 60)
            self._debug_print(f"Entry Point:    0x{entry_point:08X}")
            self._debug_print(f"Start Address:  0x{min_addr:08X}")
            self._debug_print(f"End Address:    0x{max_addr:08X}")
            self._debug_print(f"Total Size:     {total_size} bytes (0x{total_size:X})")
            self._debug_print(f"Segments:       {len(segments)}")
            self._debug_print(f"Sectors:        {sectors}")
            
            for i, seg in enumerate(segments):
                self._debug_print(f"  segment[{i}]: address= 0x{seg.address:X}, size= 0x{len(seg.data):X}")
            
            self._debug_print("=" * 60)
            
            return FirmwareImage(
                segments=segments,
                entry_point=entry_point,
                metadata={
                    'file_type': 'elf',
                    'raw_size': total_size,
                    'start_address': min_addr,
                    'end_address': max_addr,
                    'sectors': sectors,
                }
            )
            
        except Exception as e:
            self._debug_print(f"Exception: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _load_string_table(self, sh_offset: int, sh_entry_size: int, sh_str_index: int) -> bytes:
        if sh_str_index == 0:
            return b''
        sh_start = sh_offset + (sh_str_index * sh_entry_size)
        if sh_start + 40 > len(self.elf_data):
            return b''
        sh_data = self.elf_data[sh_start:sh_start + 40]
        str_offset = struct.unpack('<I', sh_data[16:20])[0]
        str_size = struct.unpack('<I', sh_data[20:24])[0]
        return self.elf_data[str_offset:str_offset + str_size]
    
    def _get_string(self, str_table: bytes, offset: int) -> str:
        if offset >= len(str_table):
            return ""
        end = str_table.find(b'\x00', offset)
        if end == -1:
            end = len(str_table)
        try:
            return str_table[offset:end].decode('utf-8')
        except:
            return ""
    
    def _parse_all_sections(self, sh_offset: int, sh_entry_size: int, sh_count: int, str_table: bytes) -> List[Dict]:
        """Parse all section headers"""
        sections = []
        
        for i in range(sh_count):
            sh_start = sh_offset + (i * sh_entry_size)
            if sh_start + 40 > len(self.elf_data):
                continue
            
            sh_data = self.elf_data[sh_start:sh_start + 40]
            
            section = {
                'index': i,
                'name': self._get_string(str_table, struct.unpack('<I', sh_data[0:4])[0]),
                'type': struct.unpack('<I', sh_data[4:8])[0],
                'flags': struct.unpack('<I', sh_data[8:12])[0],
                'addr': struct.unpack('<I', sh_data[12:16])[0],  # VMA
                'offset': struct.unpack('<I', sh_data[16:20])[0],
                'size': struct.unpack('<I', sh_data[20:24])[0],
            }
            sections.append(section)
        
        return sections
    
    def _parse_program_headers(self, ph_offset: int, ph_entry_size: int, ph_count: int) -> List[Dict]:
        """Parse program headers to get VMA->LMA mapping"""
        segments = []
        
        self._debug_print("")
        self._debug_print("Program Headers (for LMA mapping):")
        self._debug_print("-" * 50)
        
        for i in range(ph_count):
            ph_start = ph_offset + (i * ph_entry_size)
            if ph_start + 32 > len(self.elf_data):
                continue
            
            ph_data = self.elf_data[ph_start:ph_start + 32]
            
            p_type = struct.unpack('<I', ph_data[0:4])[0]
            p_offset = struct.unpack('<I', ph_data[4:8])[0]
            p_vaddr = struct.unpack('<I', ph_data[8:12])[0]
            p_paddr = struct.unpack('<I', ph_data[12:16])[0]  # LMA
            p_filesz = struct.unpack('<I', ph_data[16:20])[0]
            p_memsz = struct.unpack('<I', ph_data[20:24])[0]
            
            if p_type == self.PT_LOAD:
                seg = {
                    'vaddr': p_vaddr,
                    'paddr': p_paddr,  # LMA
                    'offset': p_offset,
                    'filesz': p_filesz,
                    'memsz': p_memsz,
                }
                segments.append(seg)
                
                self._debug_print(f"  PT_LOAD: VMA=0x{p_vaddr:08X}, LMA=0x{p_paddr:08X}, "
                                 f"filesz=0x{p_filesz:X}, offset=0x{p_offset:X}")
        
        return segments
    
    def _find_lma_for_section(self, section: Dict, ph_segments: List[Dict]) -> Optional[int]:
        """
        Find LMA (Load Memory Address) for a section using program headers.
        
        For sections in RAM (like .data), the LMA tells us where the
        initial values are stored in flash.
        """
        vma = section['addr']
        size = section['size']
        
        for ph in ph_segments:
            # Check if section VMA falls within this program header's VMA range
            ph_vma_start = ph['vaddr']
            ph_vma_end = ph_vma_start + ph['memsz']
            
            if ph_vma_start <= vma < ph_vma_end:
                # Calculate offset within the segment
                offset_in_seg = vma - ph_vma_start
                
                # LMA = p_paddr + offset
                lma = ph['paddr'] + offset_in_seg
                
                return lma
        
        return None
    
    def _extract_flash_segments(self, sections: List[Dict], ph_segments: List[Dict]) -> List[MemorySegment]:
        """Extract all flash data from sections"""
        
        segments = []
        
        self._debug_print("")
        self._debug_print("Extracting flash data from sections:")
        self._debug_print("-" * 50)
        
        for section in sections:
            name = section['name']
            sh_type = section['type']
            sh_flags = section['flags']
            sh_addr = section['addr']  # VMA
            sh_offset = section['offset']
            sh_size = section['size']
            
            # Skip empty or non-allocatable sections
            if sh_size == 0:
                continue
            if not (sh_flags & self.SHF_ALLOC):
                continue
            if sh_type == self.SHT_NOBITS:
                continue
            
            # Determine the flash address (LMA)
            if self._is_flash_address(sh_addr):
                # Section is already in flash (VMA = LMA)
                flash_addr = sh_addr
                source = "VMA (flash)"
            elif self._is_ram_address(sh_addr):
                # Section runs from RAM but may be loaded from flash
                lma = self._find_lma_for_section(section, ph_segments)
                if lma and self._is_flash_address(lma):
                    flash_addr = lma
                    source = f"LMA (0x{lma:08X})"
                else:
                    self._debug_print(f"  - {name:20s} @ 0x{sh_addr:08X} - no flash LMA found")
                    continue
            else:
                continue
            
            # Validate file offset
            if sh_offset + sh_size > len(self.elf_data):
                self._debug_print(f"  - {name:20s} - data beyond file end")
                continue
            
            # Check for ELF magic at the start (indicates wrong offset)
            if sh_offset == 0:
                test_data = self.elf_data[sh_offset:sh_offset + 4]
                if test_data == self.ELF_MAGIC:
                    self._debug_print(f"  - {name:20s} - SKIP: offset 0 contains ELF header")
                    continue
            
            # Read data
            data = self.elf_data[sh_offset:sh_offset + sh_size]
            
            segments.append(MemorySegment(address=flash_addr, data=data))
            self._debug_print(f"  ✓ {name:20s} @ 0x{flash_addr:08X}, {sh_size:6d} bytes ({source})")
        
        return segments
    
    def _merge_segments(self, segments: List[MemorySegment]) -> List[MemorySegment]:
        """Merge adjacent/overlapping segments"""
        if len(segments) <= 1:
            return segments
        
        merged = []
        current = segments[0]
        
        for next_seg in segments[1:]:
            current_end = current.address + len(current.data)
            gap = next_seg.address - current_end
            
            if gap <= 16:  # Merge if small gap
                if gap > 0:
                    padding = bytes([0xFF] * gap)
                    new_data = current.data + padding + next_seg.data
                elif gap < 0:
                    overlap = -gap
                    new_data = current.data + next_seg.data[overlap:]
                else:
                    new_data = current.data + next_seg.data
                current = MemorySegment(address=current.address, data=new_data)
            else:
                merged.append(current)
                current = next_seg
        
        merged.append(current)
        return merged
    
    def get_info(self) -> Dict:
        info = super().get_info()
        info['format'] = 'ELF'
        return info


def test_elf_parser(file_path: str):
    """Test function"""
    print("\n" + "=" * 70)
    print("ELF PARSER TEST")
    print("=" * 70)
    
    parser = ELFParser(file_path, debug=True)
    firmware = parser.parse()
    
    if firmware:
        print("\n" + "=" * 70)
        print("FINAL OUTPUT (STM32CubeProgrammer format)")
        print("=" * 70)
        print(f"Number of segments: {len(firmware.segments)}")
        for i, seg in enumerate(firmware.segments):
            print(f"segment[{i}]: address= 0x{seg.address:X}, size= 0x{len(seg.data):X}")
        print(f"\nEntry point: 0x{firmware.entry_point:08X}")
        print(f"Total size: {firmware.total_size} bytes (0x{firmware.total_size:X})")
        print(f"Sectors: {firmware.metadata.get('sectors', [])}")
        print("=" * 70)
    
    return firmware


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        test_elf_parser(sys.argv[1])
    else:
        print("Usage: python elf_parser.py <file.elf>")