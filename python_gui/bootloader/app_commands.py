"""
Application Commands Handler

Commands to communicate with the running application (not bootloader).
Used to send "Enter Bootloader Mode" command to the running application.
"""

import serial
import logging
import time
from typing import Tuple, Optional

from .protocol import (
    create_packet, parse_response,
    BootloaderError, get_error_message,
    MIN_PACKET_SIZE, HEADER_SIZE, CRC_SIZE,
    unpack_length_big_endian, SOF, ACK, NACK
)

logger = logging.getLogger(__name__)


# ============================================================================
# Application Command Codes
# ============================================================================
APP_CMD_ENTER_BOOTLOADER = 0xB0  # Enter bootloader mode

# Magic marker value (used by application internally)
BOOTLOADER_ENTRY_MARKER = 0xDEADBEEF

# RAM address where marker is stored
BOOTLOADER_MARKER_ADDRESS = 0x2000FFFC  # For 64KB RAM


class AppCommandsHandler:
    """
    Handler for sending commands to the running application
    """
    
    def __init__(self, serial_port: Optional[serial.Serial] = None):
        self.serial = serial_port
        self.last_sent_packet = b''
        self.last_received_data = b''
        self.last_error_details = ""
    
    def set_serial_port(self, serial_port: serial.Serial):
        """Set the serial port to use"""
        self.serial = serial_port
    
    def get_debug_info(self) -> str:
        """Get debug information about last command"""
        info = []
        info.append("=" * 60)
        info.append("APP COMMAND DEBUG INFO")
        info.append(f"Sent ({len(self.last_sent_packet)} bytes): "
                   f"{' '.join(f'{b:02X}' for b in self.last_sent_packet)}")
        info.append(f"Received ({len(self.last_received_data)} bytes): "
                   f"{' '.join(f'{b:02X}' for b in self.last_received_data)}")
        if self.last_error_details:
            info.append(f"Error: {self.last_error_details}")
        info.append("=" * 60)
        return "\n".join(info)
    
    def _send_command(
        self,
        cmd: int,
        data: bytes = b'',
        timeout: float = 2.0
    ) -> Tuple[bool, int, bytes, str]:
        """
        Send command to application and wait for response
        
        Args:
            cmd: Command byte
            data: Command payload
            timeout: Response timeout
            
        Returns:
            Tuple of (success, error_code, response_data, status_message)
        """
        self.last_error_details = ""
        self.last_sent_packet = b''
        self.last_received_data = b''
        
        if not self.serial or not self.serial.is_open:
            self.last_error_details = "Serial port not open"
            logger.error(self.last_error_details)
            return False, BootloaderError.ERR_TIMEOUT, b'', "Serial port not open"
        
        try:
            # Create packet
            packet = create_packet(cmd, data)
            self.last_sent_packet = packet
            
            logger.info(f"Sending command 0x{cmd:02X}")
            logger.info(f"Packet ({len(packet)} bytes): {' '.join(f'{b:02X}' for b in packet)}")
            
            # Clear buffers
            self.serial.reset_input_buffer()
            self.serial.reset_output_buffer()
            
            # Send command
            bytes_written = self.serial.write(packet)
            self.serial.flush()
            
            logger.info(f"Sent {bytes_written} bytes")
            
            # Wait for response with detailed logging
            response = b''
            start_time = time.time()
            last_log_time = start_time
            
            logger.info(f"Waiting for response (timeout: {timeout}s)...")
            
            while time.time() - start_time < timeout:
                # Check for incoming data
                waiting = self.serial.in_waiting
                
                if waiting > 0:
                    chunk = self.serial.read(waiting)
                    response += chunk
                    elapsed = time.time() - start_time
                    logger.info(f"[{elapsed:.2f}s] Received {len(chunk)} bytes: "
                               f"{' '.join(f'{b:02X}' for b in chunk)}")
                    logger.info(f"Total received: {len(response)} bytes")
                
                # Log waiting status every 0.5 seconds
                current_time = time.time()
                if current_time - last_log_time >= 0.5:
                    elapsed = current_time - start_time
                    logger.debug(f"[{elapsed:.2f}s] Waiting... (received so far: {len(response)} bytes)")
                    last_log_time = current_time
                
                # Try to parse response if we have enough data
                if len(response) >= MIN_PACKET_SIZE:
                    try:
                        # Check SOF
                        if response[0] != SOF:
                            logger.warning(f"Invalid SOF: 0x{response[0]:02X} (expected 0x{SOF:02X})")
                            self.last_error_details = f"Invalid SOF: 0x{response[0]:02X}"
                            self.last_received_data = response
                            return False, BootloaderError.ERR_UNKNOWN_CMD, b'', "Invalid response (wrong SOF)"
                        
                        # Get length
                        length = unpack_length_big_endian(response[2:4])
                        expected_len = HEADER_SIZE + length + CRC_SIZE
                        
                        logger.debug(f"Response length field: {length}, expecting {expected_len} total bytes")
                        
                        if len(response) >= expected_len:
                            self.last_received_data = response[:expected_len]
                            
                            logger.info(f"Complete response received ({len(self.last_received_data)} bytes)")
                            logger.info(f"Response: {' '.join(f'{b:02X}' for b in self.last_received_data)}")
                            
                            # Parse response
                            success, error_code, resp_data = parse_response(self.last_received_data)
                            
                            # Check response type
                            cmd_byte = self.last_received_data[1]
                            if cmd_byte == ACK:
                                logger.info(f"Got ACK, error_code: 0x{error_code:02X}")
                                return True, error_code, resp_data, "ACK received"
                            elif cmd_byte == NACK:
                                logger.warning(f"Got NACK, error_code: 0x{error_code:02X}")
                                return False, error_code, resp_data, f"NACK received (error: 0x{error_code:02X})"
                            else:
                                logger.warning(f"Unknown response type: 0x{cmd_byte:02X}")
                                return False, error_code, resp_data, f"Unknown response type: 0x{cmd_byte:02X}"
                    
                    except Exception as e:
                        logger.debug(f"Parse attempt failed: {e}")
                
                time.sleep(0.05)
            
            # Timeout reached
            elapsed = time.time() - start_time
            self.last_received_data = response
            
            if len(response) == 0:
                self.last_error_details = f"TIMEOUT: No response received after {elapsed:.2f}s"
                logger.error(self.last_error_details)
                return False, BootloaderError.ERR_TIMEOUT, b'', f"TIMEOUT: No response after {timeout}s"
            
            elif len(response) < MIN_PACKET_SIZE:
                self.last_error_details = f"TIMEOUT: Incomplete response ({len(response)} bytes) after {elapsed:.2f}s"
                logger.error(self.last_error_details)
                logger.error(f"Partial data: {' '.join(f'{b:02X}' for b in response)}")
                return False, BootloaderError.ERR_TIMEOUT, b'', f"TIMEOUT: Incomplete response ({len(response)} bytes)"
            
            else:
                self.last_error_details = f"TIMEOUT: Response parsing failed after {elapsed:.2f}s"
                logger.error(self.last_error_details)
                return False, BootloaderError.ERR_TIMEOUT, b'', "TIMEOUT: Could not parse response"
            
        except serial.SerialException as e:
            self.last_error_details = f"Serial error: {str(e)}"
            logger.exception(self.last_error_details)
            return False, BootloaderError.ERR_TIMEOUT, b'', f"Serial error: {str(e)}"
        
        except Exception as e:
            self.last_error_details = f"Error: {str(e)}"
            logger.exception(self.last_error_details)
            return False, BootloaderError.ERR_TIMEOUT, b'', f"Error: {str(e)}"
    
    def enter_bootloader(self) -> Tuple[bool, str]:
        """
        Send command to application to enter bootloader mode
        
        Returns:
            Tuple of (success, detailed_message)
        """
        logger.info("=" * 60)
        logger.info("ENTER BOOTLOADER MODE COMMAND")
        logger.info("=" * 60)
        
        # Send command with NO payload
        success, error_code, resp_data, status_msg = self._send_command(
            APP_CMD_ENTER_BOOTLOADER,
            data=b'',
            timeout=3.0  # Longer timeout
        )
        
        # Build detailed message
        details = []
        details.append(f"Command: 0x{APP_CMD_ENTER_BOOTLOADER:02X} (Enter Bootloader)")
        details.append(f"Status: {status_msg}")
        details.append(f"Error Code: 0x{error_code:02X} ({get_error_message(error_code)})")
        details.append("")
        details.append("Packet Details:")
        details.append(f"  Sent: {' '.join(f'{b:02X}' for b in self.last_sent_packet)}")
        details.append(f"  Received: {' '.join(f'{b:02X}' for b in self.last_received_data) if self.last_received_data else '(none)'}")
        
        if self.last_error_details:
            details.append("")
            details.append(f"Error Details: {self.last_error_details}")
        
        detailed_msg = "\n".join(details)
        
        if success:
            logger.info("✓ Command successful")
            return True, f"SUCCESS: Application will reset into bootloader\n\n{detailed_msg}"
        else:
            logger.error(f"✗ Command failed: {status_msg}")
            return False, f"FAILED: {status_msg}\n\n{detailed_msg}"