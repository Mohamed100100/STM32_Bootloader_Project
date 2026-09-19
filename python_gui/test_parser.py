#!/usr/bin/env python3
"""Quick test for ELF parser"""

import sys
sys.path.insert(0, '.')

from parsers.elf_parser import ELFParser

def main():
    if len(sys.argv) < 2:
        print("Usage: python test_parser.py <elf_file>")
        return
    
    file_path = sys.argv[1]
    
    print("=" * 70)
    print(f"Testing: {file_path}")
    print("=" * 70)
    
    parser = ELFParser(file_path, debug=True)
    firmware = parser.parse()
    
    if firmware:
        print("\n" + "=" * 70)
        print("SUCCESS!")
        print("=" * 70)
        print(f"Entry Point:    0x{firmware.entry_point:08X}")
        print(f"Total Size:     {firmware.total_size} bytes")
        
        min_addr, max_addr = firmware.address_range
        print(f"Start Address:  0x{min_addr:08X}")
        print(f"End Address:    0x{max_addr:08X}")
        
        # Get sectors
        sectors = firmware.metadata.get('sectors', [])
        print(f"Sectors:        {sectors}")
        
        print("\nSegments:")
        for i, seg in enumerate(firmware.segments):
            end = seg.address + len(seg.data)
            print(f"  [{i}] 0x{seg.address:08X} - 0x{end:08X} ({len(seg.data)} bytes)")
    else:
        print("FAILED!")

if __name__ == "__main__":
    main()