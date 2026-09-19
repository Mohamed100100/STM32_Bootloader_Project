"""
Parser Factory - Automatically select appropriate parser for file
"""

from typing import Optional, List, Type, Dict
from pathlib import Path
import logging

from .base_parser import BaseParser, FirmwareImage
from .bin_parser import BinaryParser
from .hex_parser import IntelHexParser
from .elf_parser import ELFParser

logger = logging.getLogger(__name__)


class ParserFactory:
    """Factory for creating appropriate parser based on file type"""
    
    # Registry of available parsers
    _parsers: List[Type[BaseParser]] = [
        BinaryParser,
        IntelHexParser,
        ELFParser,
    ]
    
    @classmethod
    def register_parser(cls, parser_class: Type[BaseParser]):
        """
        Register a new parser
        
        Args:
            parser_class: Parser class to register
        """
        if parser_class not in cls._parsers:
            cls._parsers.append(parser_class)
            logger.info(f"Registered parser: {parser_class.__name__}")
    
    @classmethod
    def get_parser(cls, file_path: str, **kwargs) -> Optional[BaseParser]:
        """
        Get appropriate parser for file
        
        Args:
            file_path: Path to firmware file
            **kwargs: Additional arguments for parser
                      - base_address: Base address for binary files (default: 0x08008000)
        
        Returns:
            Parser instance or None if no suitable parser found
        """
        path = Path(file_path)
        
        if not path.exists():
            logger.error(f"File not found: {file_path}")
            return None
        
        # Try each registered parser
        for parser_class in cls._parsers:
            if parser_class.supports_file(file_path):
                logger.info(f"Using parser: {parser_class.__name__}")
                
                # Special handling for BinaryParser (needs base_address)
                if parser_class == BinaryParser:
                    base_address = kwargs.get('base_address', None)
                    if base_address is not None:
                        logger.info(f"Binary base address: 0x{base_address:08X}")
                        return parser_class(file_path, base_address=base_address)
                    else:
                        # Use default
                        return parser_class(file_path)
                else:
                    return parser_class(file_path)
        
        logger.error(f"No parser found for file: {file_path}")
        return None
    
    @classmethod
    def parse_file(cls, file_path: str, **kwargs) -> Optional[FirmwareImage]:
        """
        Parse firmware file (convenience method)
        
        Args:
            file_path: Path to firmware file
            **kwargs: Additional arguments for parser
                      - base_address: Base address for binary files
        
        Returns:
            FirmwareImage or None if parsing failed
        """
        parser = cls.get_parser(file_path, **kwargs)
        if parser:
            return parser.parse()
        return None
    
    @classmethod
    def get_supported_extensions(cls) -> List[str]:
        """Get list of all supported file extensions"""
        extensions = []
        for parser_class in cls._parsers:
            extensions.extend(parser_class.SUPPORTED_EXTENSIONS)
        return list(set(extensions))  # Remove duplicates
    
    @classmethod
    def get_parsers_info(cls) -> List[Dict]:
        """Get information about all registered parsers"""
        info = []
        for parser_class in cls._parsers:
            info.append({
                'name': parser_class.__name__,
                'extensions': parser_class.SUPPORTED_EXTENSIONS
            })
        return info