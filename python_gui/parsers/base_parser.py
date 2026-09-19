"""
Base Parser - Abstract class for all firmware parsers
"""

from abc import ABC, abstractmethod
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

@dataclass
class MemorySegment:
    """Represents a contiguous memory segment"""
    address: int        # Start address
    data: bytes         # Data bytes
    
    def __len__(self) -> int:
        return len(self.data)
    
    def __repr__(self) -> str:
        return f"MemorySegment(addr=0x{self.address:08X}, size={len(self.data)})"

@dataclass
class FirmwareImage:
    """Container for parsed firmware image"""
    segments: List[MemorySegment]
    entry_point: Optional[int] = None
    metadata: Dict[str, any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}
        # Sort segments by address
        self.segments.sort(key=lambda s: s.address)
    
    @property
    def total_size(self) -> int:
        """Total size of all segments"""
        return sum(len(seg.data) for seg in self.segments)
    
    @property
    def address_range(self) -> Tuple[int, int]:
        """Get (min_addr, max_addr) range"""
        if not self.segments:
            return (0, 0)
        min_addr = self.segments[0].address
        last_seg = self.segments[-1]
        max_addr = last_seg.address + len(last_seg.data)
        return (min_addr, max_addr)
    
    def get_data_at(self, address: int, length: int) -> Optional[bytes]:
        """Get data at specific address"""
        for segment in self.segments:
            seg_end = segment.address + len(segment.data)
            if segment.address <= address < seg_end:
                offset = address - segment.address
                return segment.data[offset:offset+length]
        return None
    
    def merge_adjacent_segments(self, max_gap: int = 0):
        """
        Merge segments that are adjacent or close together
        
        Args:
            max_gap: Maximum gap size to merge (0 = only adjacent)
        """
        if len(self.segments) < 2:
            return
        
        merged = [self.segments[0]]
        
        for current in self.segments[1:]:
            last = merged[-1]
            last_end = last.address + len(last.data)
            gap = current.address - last_end
            
            if gap <= max_gap:
                # Merge segments
                if gap > 0:
                    # Fill gap with 0xFF
                    padding = bytes([0xFF] * gap)
                    merged[-1] = MemorySegment(
                        last.address,
                        last.data + padding + current.data
                    )
                else:
                    # Adjacent or overlapping
                    merged[-1] = MemorySegment(
                        last.address,
                        last.data + current.data
                    )
            else:
                merged.append(current)
        
        self.segments = merged


class BaseParser(ABC):
    """Abstract base class for firmware file parsers"""
    
    # File extensions supported by this parser
    SUPPORTED_EXTENSIONS: List[str] = []
    
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.logger = logging.getLogger(self.__class__.__name__)
    
    @classmethod
    def supports_file(cls, file_path: str) -> bool:
        """Check if this parser supports the given file"""
        return any(file_path.lower().endswith(ext) for ext in cls.SUPPORTED_EXTENSIONS)
    
    @abstractmethod
    def parse(self) -> Optional[FirmwareImage]:
        """
        Parse the firmware file
        
        Returns:
            FirmwareImage object or None if parsing failed
        """
        pass
    
    @abstractmethod
    def validate(self) -> Tuple[bool, str]:
        """
        Validate the firmware file format
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        pass
    
    def get_info(self) -> Dict[str, any]:
        """
        Get information about the firmware file
        
        Returns:
            Dictionary with file information
        """
        return {
            'file_path': self.file_path,
            'parser': self.__class__.__name__,
            'supported_extensions': self.SUPPORTED_EXTENSIONS
        }