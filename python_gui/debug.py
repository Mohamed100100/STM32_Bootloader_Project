#!/usr/bin/env python3
"""
Debug Test Script - Test bootloader communication directly
"""

import serial
import time
import sys

# ============================================================================
# CONFIGURATION - Update these for your setup
# ============================================================================
PORT = "/dev/ttyUSB1"  # Change to your port (COM3 on Windows)
BAUDRATE = 115200

# ============================================================================
# Protocol Constants
# ============================================================================
SOF = 0xAA
ACK = 0x79
NACK = 0x1F

CMD_GET_VERSION = 0x01
CMD_GET_CHIP_ID = 0x02
CMD_READ_MEMORY = 0x11

# ============================================================================
# CRC Calculation (matches STM32)
# ============================================================================
def calculate_crc32_stm32(data: bytes) -> int:
    """Calculate CRC-32 compatible with STM32 hardware"""
    CRC32_POLYNOMIAL = 0x04C11DB7
    crc = 0xFFFFFFFF
    
    # Pad to multiple of 4 bytes
    padded = bytearray(data)
    while len(padded) % 4 != 0:
        padded.append(0xFF)
    
    # Process as little-endian 32-bit words
    for i in range(0, len(padded), 4):
        word = (padded[i] |
                (padded[i + 1] << 8) |
                (padded[i + 2] << 16) |
                (padded[i + 3] << 24))
        
        crc ^= word
        
        for _ in range(32):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ CRC32_POLYNOMIAL) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    
    return crc

# ============================================================================
# Packet Functions
# ============================================================================
def pack_length_big_endian(length: int) -> bytes:
    """Pack length as big-endian"""
    return bytes([(length >> 8) & 0xFF, length & 0xFF])

def pack_crc_big_endian(crc: int) -> bytes:
    """Pack CRC as big-endian"""
    return bytes([
        (crc >> 24) & 0xFF,
        (crc >> 16) & 0xFF,
        (crc >> 8) & 0xFF,
        crc & 0xFF,
    ])

def pack_address_big_endian(address: int) -> bytes:
    """Pack 32-bit address as big-endian"""
    return bytes([
        (address >> 24) & 0xFF,
        (address >> 16) & 0xFF,
        (address >> 8) & 0xFF,
        address & 0xFF,
    ])

def create_packet(cmd: int, data: bytes = b'') -> bytes:
    """Create a bootloader packet"""
    packet = bytearray()
    packet.append(SOF)
    packet.append(cmd)
    packet.extend(pack_length_big_endian(len(data)))
    packet.extend(data)
    
    crc = calculate_crc32_stm32(bytes(packet))
    packet.extend(pack_crc_big_endian(crc))
    
    return bytes(packet)

def unpack_length_big_endian(data: bytes) -> int:
    """Unpack length from big-endian"""
    return (data[0] << 8) | data[1]

def format_hex(data: bytes) -> str:
    """Format bytes as hex string"""
    return ' '.join(f'{b:02X}' for b in data)

# ============================================================================
# Test Functions
# ============================================================================
def test_get_version(ser):
    """Test GET_VERSION command"""
    print("\n" + "=" * 60)
    print("TEST: GET_VERSION (0x01)")
    print("=" * 60)
    
    # Create packet
    packet = create_packet(CMD_GET_VERSION)
    
    print(f"Sending: {format_hex(packet)}")
    print(f"  SOF: 0x{packet[0]:02X}")
    print(f"  CMD: 0x{packet[1]:02X}")
    print(f"  LEN: {unpack_length_big_endian(packet[2:4])}")
    print(f"  CRC: 0x{int.from_bytes(packet[-4:], 'big'):08X}")
    
    # Send
    ser.reset_input_buffer()
    ser.write(packet)
    ser.flush()
    
    # Wait and receive
    time.sleep(0.2)
    
    response = b''
    start = time.time()
    while time.time() - start < 2.0:
        if ser.in_waiting > 0:
            chunk = ser.read(ser.in_waiting)
            response += chunk
            print(f"  Received chunk: {format_hex(chunk)}")
        
        if len(response) >= 8:
            length = unpack_length_big_endian(response[2:4])
            expected = 4 + length + 4
            if len(response) >= expected:
                break
        
        time.sleep(0.01)
    
    if response:
        print(f"\nReceived ({len(response)} bytes): {format_hex(response)}")
        if len(response) >= 4:
            print(f"  SOF: 0x{response[0]:02X}")
            print(f"  CMD: 0x{response[1]:02X} ({'ACK' if response[1] == ACK else 'NACK' if response[1] == NACK else 'OTHER'})")
            print(f"  LEN: {unpack_length_big_endian(response[2:4])}")
        return True
    else:
        print("\nNo response received!")
        return False

def test_read_memory(ser, address=0x08000000, length=4):
    """Test READ_MEMORY command"""
    print("\n" + "=" * 60)
    print(f"TEST: READ_MEMORY (0x11) - Address=0x{address:08X}, Length={length}")
    print("=" * 60)
    
    # Create payload: Address (4 bytes big-endian) + Length (1 byte)
    payload = pack_address_big_endian(address) + bytes([length])
    
    print(f"Payload: {format_hex(payload)}")
    print(f"  Address bytes: {format_hex(payload[0:4])} -> 0x{address:08X}")
    print(f"  Length byte: 0x{payload[4]:02X} -> {length}")
    
    # Create packet
    packet = create_packet(CMD_READ_MEMORY, payload)
    
    print(f"\nFull packet ({len(packet)} bytes): {format_hex(packet)}")
    print(f"  [0]   SOF: 0x{packet[0]:02X}")
    print(f"  [1]   CMD: 0x{packet[1]:02X}")
    print(f"  [2-3] LEN: {unpack_length_big_endian(packet[2:4])} (bytes: {format_hex(packet[2:4])})")
    print(f"  [4-7] ADDR: 0x{address:08X} (bytes: {format_hex(packet[4:8])})")
    print(f"  [8]   SIZE: {length} (byte: 0x{packet[8]:02X})")
    print(f"  [9-12] CRC: 0x{int.from_bytes(packet[-4:], 'big'):08X}")
    
    # Verify CRC calculation
    crc_data = packet[:-4]
    calc_crc = calculate_crc32_stm32(crc_data)
    print(f"\nCRC verification:")
    print(f"  Data for CRC: {format_hex(crc_data)}")
    print(f"  Calculated: 0x{calc_crc:08X}")
    
    # Send
    print(f"\nSending packet...")
    ser.reset_input_buffer()
    ser.write(packet)
    ser.flush()
    
    # Wait and receive
    print("Waiting for response...")
    time.sleep(0.2)
    
    response = b''
    start = time.time()
    timeout = 3.0
    
    while time.time() - start < timeout:
        if ser.in_waiting > 0:
            chunk = ser.read(ser.in_waiting)
            response += chunk
            elapsed = time.time() - start
            print(f"  [{elapsed:.2f}s] Received {len(chunk)} bytes: {format_hex(chunk)}")
        
        if len(response) >= 8:
            resp_length = unpack_length_big_endian(response[2:4])
            expected = 4 + resp_length + 4
            print(f"  Parsed length={resp_length}, expected total={expected}, have={len(response)}")
            if len(response) >= expected:
                print("  Complete packet received!")
                break
        
        time.sleep(0.05)
    
    elapsed = time.time() - start
    
    if response:
        print(f"\n{'='*40}")
        print(f"RESPONSE ({len(response)} bytes after {elapsed:.2f}s):")
        print(f"{'='*40}")
        print(f"  Raw: {format_hex(response)}")
        
        if len(response) >= 4:
            print(f"  [0]   SOF: 0x{response[0]:02X} {'✓' if response[0] == SOF else '✗'}")
            print(f"  [1]   CMD: 0x{response[1]:02X} ({'ACK' if response[1] == ACK else 'NACK' if response[1] == NACK else 'OTHER'})")
            print(f"  [2-3] LEN: {unpack_length_big_endian(response[2:4])}")
            
            if response[1] == ACK and len(response) >= 5:
                print(f"  [4]   ERR: 0x{response[4]:02X}")
                resp_len = unpack_length_big_endian(response[2:4])
                if resp_len > 1:
                    data = response[5:5+resp_len-1]
                    print(f"  [5..] DATA ({len(data)} bytes): {format_hex(data)}")
            elif response[1] == NACK and len(response) >= 5:
                print(f"  [4]   ERR: 0x{response[4]:02X}")
        
        return True
    else:
        print(f"\nNO RESPONSE after {elapsed:.2f}s!")
        print("Possible causes:")
        print("  1. STM32 not receiving the packet")
        print("  2. STM32 CRC check failing")
        print("  3. STM32 not recognizing CMD 0x11")
        print("  4. STM32 crashing during processing")
        return False

def test_raw_bytes(ser):
    """Send raw bytes and see if STM32 responds"""
    print("\n" + "=" * 60)
    print("TEST: RAW BYTE ECHO")
    print("=" * 60)
    
    # Just send a simple byte and see if anything comes back
    test_byte = b'\xAA'
    print(f"Sending single byte: {format_hex(test_byte)}")
    
    ser.reset_input_buffer()
    ser.write(test_byte)
    ser.flush()
    
    time.sleep(0.5)
    
    if ser.in_waiting > 0:
        response = ser.read(ser.in_waiting)
        print(f"Received: {format_hex(response)}")
    else:
        print("No response")

def interactive_test(ser):
    """Interactive packet sending"""
    print("\n" + "=" * 60)
    print("INTERACTIVE MODE")
    print("=" * 60)
    print("Enter hex bytes to send (e.g., 'AA 01 00 00 CF 23 BA C3')")
    print("Or 'q' to quit")
    
    while True:
        try:
            user_input = input("\n> ").strip()
            
            if user_input.lower() == 'q':
                break
            
            # Parse hex input
            hex_bytes = bytes.fromhex(user_input.replace(' ', ''))
            
            print(f"Sending: {format_hex(hex_bytes)}")
            
            ser.reset_input_buffer()
            ser.write(hex_bytes)
            ser.flush()
            
            time.sleep(0.3)
            
            response = b''
            start = time.time()
            while time.time() - start < 2.0:
                if ser.in_waiting > 0:
                    chunk = ser.read(ser.in_waiting)
                    response += chunk
                time.sleep(0.05)
            
            if response:
                print(f"Received ({len(response)} bytes): {format_hex(response)}")
            else:
                print("No response")
                
        except ValueError as e:
            print(f"Invalid hex input: {e}")
        except KeyboardInterrupt:
            break

# ============================================================================
# Main
# ============================================================================
def main():
    print("=" * 60)
    print("BOOTLOADER DEBUG TEST")
    print("=" * 60)
    print(f"Port: {PORT}")
    print(f"Baudrate: {BAUDRATE}")
    
    try:
        ser = serial.Serial(
            port=PORT,
            baudrate=BAUDRATE,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=1.0
        )
        
        print(f"Connected to {PORT}")
        
        # Clear buffers
        time.sleep(0.1)
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        
        if ser.in_waiting > 0:
            stale = ser.read(ser.in_waiting)
            print(f"Cleared {len(stale)} bytes of stale data")
        
        # Run tests
        print("\n" + "#" * 60)
        print("# RUNNING TESTS")
        print("#" * 60)
        
        # Test 1: Get Version (should work based on previous tests)
        test_get_version(ser)
        
        input("\nPress Enter to test READ_MEMORY...")
        
        # Test 2: Read Memory
        test_read_memory(ser, address=0x08000000, length=4)
        
        input("\nPress Enter for interactive mode...")
        
        # Interactive mode
        interactive_test(ser)
        
        ser.close()
        print("\nDisconnected")
        
    except serial.SerialException as e:
        print(f"Serial error: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted")
        sys.exit(0)

if __name__ == "__main__":
    main()