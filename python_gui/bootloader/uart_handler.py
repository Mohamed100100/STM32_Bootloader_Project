"""
UART Communication Handler
"""

import serial
import serial.tools.list_ports
from typing import List, Optional, Tuple
import time
import logging

from .protocol import (
    create_packet, parse_response,
    BootloaderCommand, BootloaderError, get_error_message,
    TIMEOUT_DEFAULT, TIMEOUT_ERASE, TIMEOUT_MASS_ERASE,
    MAX_DATA_SIZE, APP_START,
    MIN_PACKET_SIZE, HEADER_SIZE, CRC_SIZE,
    unpack_length_big_endian, pack_address_big_endian
)
from .exceptions import CommunicationError, TimeoutError, ConnectionError

logger = logging.getLogger(__name__)


def pack_uint16_big_endian(value: int) -> bytes:
    """Pack 16-bit value as big-endian (HIGH byte first)"""
    return bytes([
        (value >> 8) & 0xFF,
        value & 0xFF,
    ])


class UARTHandler:
    """UART communication with bootloader"""
    
    def __init__(self):
        self.serial: Optional[serial.Serial] = None
        self.is_connected = False
        self.port_name = ""
        self.baudrate = 115200
        self.last_error_details = ""
        self.last_sent_packet = b''
        self.last_received_data = b''
    
    @staticmethod
    def get_available_ports() -> List[dict]:
        ports = []
        for port in serial.tools.list_ports.comports():
            ports.append({
                'device': port.device,
                'description': port.description,
                'hwid': port.hwid
            })
        return ports
    
    @staticmethod
    def get_port_names() -> List[str]:
        return [port.device for port in serial.tools.list_ports.comports()]
    
    def connect(self, port: str, baudrate: int = 115200) -> Tuple[bool, str]:
        if self.is_connected:
            self.disconnect()
        
        try:
            self.serial = serial.Serial(
                port=port,
                baudrate=baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=TIMEOUT_DEFAULT,
                write_timeout=TIMEOUT_DEFAULT
            )
            
            time.sleep(0.1)
            self.serial.reset_input_buffer()
            self.serial.reset_output_buffer()
            
            if self.serial.in_waiting > 0:
                self.serial.read(self.serial.in_waiting)
            
            self.is_connected = True
            self.port_name = port
            self.baudrate = baudrate
            
            logger.info(f"Connected to {port} at {baudrate} baud")
            return True, f"Connected to {port} at {baudrate} baud"
            
        except serial.SerialException as e:
            logger.error(f"Connection failed: {e}")
            return False, f"Connection failed: {str(e)}"
    
    def disconnect(self):
        if self.serial and self.serial.is_open:
            self.serial.close()
        self.is_connected = False
        self.port_name = ""
        logger.info("Disconnected")
    
    def get_debug_info(self) -> str:
        info = []
        info.append("=" * 60)
        info.append("DEBUG INFO")
        info.append(f"Sent ({len(self.last_sent_packet)} bytes): {' '.join(f'{b:02X}' for b in self.last_sent_packet)}")
        info.append(f"Received ({len(self.last_received_data)} bytes): {' '.join(f'{b:02X}' for b in self.last_received_data)}")
        if self.last_error_details:
            info.append(f"Error: {self.last_error_details}")
        info.append("=" * 60)
        return "\n".join(info)
    
    def send_command(
        self,
        cmd: int,
        data: bytes = b'',
        timeout: float = TIMEOUT_DEFAULT,
        allow_partial: bool = False  # NEW parameter
    ) -> Tuple[bool, int, bytes]:
        """
        Send command and receive response
        
        Args:
            cmd: Command byte
            data: Command data/payload
            timeout: Response timeout in seconds
            allow_partial: If True, accept partial responses (for commands that may disconnect)
        
        Returns:
            Tuple of (success, error_code, response_data)
        """
        self.last_error_details = ""
        self.last_sent_packet = b''
        self.last_received_data = b''
        
        if not self.is_connected or not self.serial:
            self.last_error_details = "Not connected"
            return False, BootloaderError.ERR_TIMEOUT, b''
        
        try:
            # Create packet
            packet = create_packet(cmd, data)
            self.last_sent_packet = packet
            
            # Clear buffers
            self.serial.reset_input_buffer()
            self.serial.reset_output_buffer()
            
            # Send packet
            self.serial.write(packet)
            self.serial.flush()
            
            logger.info(f"Sent ({len(packet)} bytes): {' '.join(f'{b:02X}' for b in packet)}")
            
            # Wait for response
            time.sleep(0.2)
            
            response = b''
            start_time = time.time()
            
            while time.time() - start_time < timeout:
                if self.serial.in_waiting > 0:
                    chunk = self.serial.read(self.serial.in_waiting)
                    response += chunk
                    logger.debug(f"Received chunk: {' '.join(f'{b:02X}' for b in chunk)}")
                
                # Check if complete packet
                if len(response) >= MIN_PACKET_SIZE:
                    length = unpack_length_big_endian(response[2:4])
                    expected = HEADER_SIZE + length + CRC_SIZE
                    
                    if len(response) >= expected:
                        self.last_received_data = response[:expected]
                        logger.info(f"Received ({len(self.last_received_data)} bytes): {' '.join(f'{b:02X}' for b in self.last_received_data)}")
                        return parse_response(self.last_received_data)
                
                # NEW: Handle partial response for commands that may disconnect
                if allow_partial and len(response) > 0:
                    # If we received SOF (0xAA) and some time has passed, assume device disconnected
                    if response[0] == 0xAA and (time.time() - start_time) > 0.5:
                        logger.info("Partial response received, device likely disconnected")
                        # Return success with empty data
                        return True, BootloaderError.ERR_OK, b''
                
                time.sleep(0.05)
            
            # Timeout
            self.last_received_data = response
            
            # NEW: Special handling for partial responses
            if allow_partial and len(response) > 0 and response[0] == 0xAA:
                logger.info("Timeout but received SOF, assuming successful disconnect")
                return True, BootloaderError.ERR_OK, b''
            
            self.last_error_details = f"Timeout after {timeout}s, received {len(response)} bytes"
            if response:
                self.last_error_details += f": {' '.join(f'{b:02X}' for b in response)}"
            
            logger.warning(self.last_error_details)
            return False, BootloaderError.ERR_TIMEOUT, b''
            
        except Exception as e:
            self.last_error_details = f"Error: {str(e)}"
            logger.exception(self.last_error_details)
            return False, BootloaderError.ERR_TIMEOUT, b''
    
    # =========================================================================
    # High-level Commands
    # =========================================================================
    
    def get_version(self) -> Tuple[bool, Optional[Tuple[int, int, int]], str]:
        logger.info("GET_VERSION")
        success, error, data = self.send_command(BootloaderCommand.CMD_GET_VERSION)
        
        if success and len(data) >= 3:
            version = (data[0], data[1], data[2])
            return True, version, ""
        
        return False, None, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def get_chip_id(self) -> Tuple[bool, Optional[int], str]:
        logger.info("GET_CHIP_ID")
        success, error, data = self.send_command(BootloaderCommand.CMD_GET_CHIP_ID)
        
        if success and len(data) >= 2:
            chip_id = (data[0] << 8) | data[1]
            return True, chip_id, ""
        
        return False, None, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def erase_sector(self, sector: int) -> Tuple[bool, str]:
        """
        Erase specific sector.
        Valid sectors: 0-5 (sectors 6 and 7 are not available)
        """
        if sector < 0 or sector > 5:
            return False, "Invalid sector (must be 0-5)"
        
        logger.info(f"ERASE_SECTOR {sector}")
        success, error, _ = self.send_command(
            BootloaderCommand.CMD_ERASE_SECTOR,
            bytes([sector]),
            timeout=TIMEOUT_ERASE
        )
        
        if success:
            return True, f"Sector {sector} erased"
        return False, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def mass_erase(self) -> Tuple[bool, str]:
        logger.info("MASS_ERASE")
        success, error, _ = self.send_command(
            BootloaderCommand.CMD_MASS_ERASE,
            timeout=TIMEOUT_MASS_ERASE
        )
        
        if success:
            return True, "Mass erase completed"
        return False, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def write_memory(self, address: int, data: bytes) -> Tuple[bool, str]:
        if len(data) > MAX_DATA_SIZE:
            return False, f"Data too large (max {MAX_DATA_SIZE})"
        
        logger.info(f"WRITE_MEMORY 0x{address:08X}, {len(data)} bytes")
        
        # Payload: Address (4 bytes big-endian) + Data
        payload = pack_address_big_endian(address) + data
        
        success, error, _ = self.send_command(
            BootloaderCommand.CMD_WRITE_MEMORY,
            payload,
            timeout=TIMEOUT_DEFAULT * 2
        )
        
        if success:
            return True, f"Written {len(data)} bytes at 0x{address:08X}"
        return False, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def read_memory(self, address: int, length: int) -> Tuple[bool, bytes, str]:
        """
        Read memory from device.
        
        Payload format:
            [0-3] Address (4 bytes, big-endian)
            [4-5] Length (2 bytes, big-endian, 1-256)
        
        Args:
            address: Start address (32-bit)
            length: Number of bytes to read (1-256)
        
        Returns:
            Tuple of (success, data, error_details)
        """
        if length < 1 or length > MAX_DATA_SIZE:
            return False, b'', f"Invalid length (must be 1-{MAX_DATA_SIZE})"
        
        logger.info(f"READ_MEMORY 0x{address:08X}, {length} bytes")
        
        # Payload: Address (4 bytes big-endian) + Length (2 bytes big-endian)
        payload = pack_address_big_endian(address) + pack_uint16_big_endian(length)
        
        logger.debug(f"Payload: {' '.join(f'{b:02X}' for b in payload)}")
        
        success, error, data = self.send_command(
            BootloaderCommand.CMD_READ_MEMORY,
            payload,
            timeout=TIMEOUT_DEFAULT * 2
        )
        
        if success:
            logger.info(f"Read {len(data)} bytes: {' '.join(f'{b:02X}' for b in data)}")
            return True, data, ""
        
        return False, b'', f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def jump_to_app(self, address: int = APP_START) -> Tuple[bool, str]:
        """
        Jump to application at specified address
        
        Note: Device may disconnect immediately after jumping, so we allow partial responses.
        """
        logger.info(f"JUMP_TO_APP 0x{address:08X}")
        
        payload = pack_address_big_endian(address)
        
        # Use longer timeout and allow partial response (device will disconnect/reset)
        success, error, _ = self.send_command(
            BootloaderCommand.CMD_JUMP_TO_APP,
            payload,
            timeout=2.0,
            allow_partial=True  # Device may disconnect before sending complete response
        )
        
        if success:
            return True, f"Jumped to 0x{address:08X}"
        
        return False, f"{get_error_message(error)}\n{self.get_debug_info()}"
    
    def reset_mcu(self) -> Tuple[bool, str]:
        """
        Reset the MCU
        
        Note: Device will disconnect immediately, so we allow partial responses.
        """
        logger.info("RESET")
        
        # Device will reset immediately, allow partial response
        success, error, _ = self.send_command(
            BootloaderCommand.CMD_RESET,
            timeout=1.0,
            allow_partial=True  # Device will reset/disconnect
        )
        
        return True, "Reset command sent (device will reset)"

    def activate_app(self, app_size: int, sectors: int, start_address: int) -> Tuple[bool, str]:
        """
        Activate application - send size, sectors, and start address.

        Args:
            app_size: Total application size in bytes
            sectors: Bitmap of sectors used (1 byte: bit 0 = sector 0, etc.)
            start_address: Application start address (32-bit)

        Returns:
            Tuple of (success, message)
        """
        logger.info(f"ACTIVATE_APP: size={app_size}, sectors=0x{sectors:02X}, start=0x{start_address:08X}")

        # Build payload: APP_SIZE (4 bytes BE) + START_ADDRESS (4 bytes BE) + SECTORS (1 byte)
        payload = bytearray()

        # App size - big endian (4 bytes)
        payload.append((app_size >> 24) & 0xFF)
        payload.append((app_size >> 16) & 0xFF)
        payload.append((app_size >> 8) & 0xFF)
        payload.append(app_size & 0xFF)

        # Start address - big endian (4 bytes)
        payload.append((start_address >> 24) & 0xFF)
        payload.append((start_address >> 16) & 0xFF)
        payload.append((start_address >> 8) & 0xFF)
        payload.append(start_address & 0xFF)

        # Sectors bitmap - 1 byte only
        payload.append(sectors & 0xFF)

        logger.debug(f"Payload ({len(payload)} bytes): {' '.join(f'{b:02X}' for b in payload)}")

        success, error, _ = self.send_command(
            BootloaderCommand.CMD_ACTIVATE_APP,
            data=bytes(payload),
            timeout=TIMEOUT_DEFAULT * 2
        )

        if success:
            return True, f"Application activated (size={app_size}, start=0x{start_address:08X}, sectors=0x{sectors:02X})"

        return False, f"{get_error_message(error)}\n{self.get_debug_info()}"