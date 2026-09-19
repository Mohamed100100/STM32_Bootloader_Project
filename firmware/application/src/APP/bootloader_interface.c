/******************************************************************************/
/* @file    bootloader_interface.c                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Bootloader Interface Implementation (App Side) — 0xB0 Handler    */
/* @details Implements the application-side listener for the host's          */
/*          "Enter Bootloader Mode" command (0xB0). This allows the host     */
/*          GUI (python_gui — Enter Bootloader button) to request the        */
/*          running application to reset into the bootloader without          */
/*          physical BOOT0 button or power cycle.                             */
/*                                                                            */
/*          Protocol (minimal, app only):                                     */
/*            Host → App: [SOF 0xAA | CMD 0xB0 | LEN 0x0000 | CRC BE 4B]     */
/*            App  → Host: [SOF 0xAA | ACK 0x79 | LEN 0x0001 | 0x00 | CRC]   */
/*                                                                            */
/*          After ACK:                                                        */
/*            1. Write 0x11223344 to 0x2000FFFC (last 4B of 64KB RAM)         */
/*            2. Busy-wait to let ACK transmit                                */
/*            3. System_Reset() — bootloader sees marker and stays active     */
/*                                                                            */
/*          State machine is IRQ-driven via HSERIAL async RX (same pattern   */
/*          as bootloader.c but only handles 0xB0).                           */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#include "APP/bootloader_interface.h"
#include "MCAL/CRC_Driver/crc.h"
#include "MCAL/util.h"
#include "HAL/HSERIAL_Driver/hserial.h"

/******************************************************************************/
/* Protocol Constants — Packet Framing (same as bootloader)                   */
/******************************************************************************/
#define FRAME_START_BYTE (0xAA)  /**< SOF marker */
#define FRAME_ACK_BYTE (0x79)    /**< ACK */
#define FRAME_NACK_BYTE (0x1F)   /**< NACK */
#define MAX_FRAME_SIZE (12)      /**< Max packet = header(4) + max payload(4) + CRC(4) — minimal for 0xB0 */
#define HEADER_SIZE (4)          /**< SOF(1) + CMD(1) + LEN(2) */
#define LENGTH_INDEX_HIGH (2)    /**< LEN high byte index (BE) */
#define LENGTH_INDEX_LOW (3)     /**< LEN low byte index (BE) */
#define CRC_SIZE (4)             /**< CRC32 size */
#define COMMAND_INDEX (1)        /**< CMD byte index */

/******************************************************************************/
/* Command Codes (App Side)                                                   */
/******************************************************************************/
#define ENTER_BOOTLOADER_COMMAND (0xB0)       /**< Host requests app to reset into bootloader */
#define ENTER_BOOTLOADER_PAYLOAD_SIZE (0)    /**< 0xB0 has no payload */

/******************************************************************************/
/* Error Codes                                                                */
/******************************************************************************/
#define ERR_OK (0x00)              /**< Success */
#define ERR_UNKNOWN_CMD (0x01)     /**< Unknown command */
#define ERR_INVALID_LENGTH (0x02)  /**< Length mismatch */
#define ERR_CRC_MISMATCH (0x03)    /**< CRC error */
                                     
/******************************************************************************/
/* RAM Marker — handshake between app and bootloader                          */
/******************************************************************************/
#define BOOTLOADER_MARKER_ADDRESS   (0x2000FFFC)  /**< Last 4B of 64KB SRAM */
#define BOOTLOADER_MARKER_VALUE     (0x11223344)  /**< Marker value = stay in bootloader */

/******************************************************************************/
/* Type Definitions                                                           */
/******************************************************************************/
typedef enum {
  BOOTLOADER_STATE_NO_OPERATION = 0,  /**< Idle */
  BOOTLOADER_STATE_WAIT_FOR_HEADER,   /**< Waiting for 4B header */
  BOOTLOADER_STATE_WAIT_FOR_PAYLOAD,  /**< Waiting for payload+CRC */
  BOOTLOADER_STATE_PROCESS_HEADER,    /**< Processing header */
  BOOTLOADER_STATE_ERROR,             /**< Error */
} BootloaderState_t;
typedef uint8_t  Command_t;   /**< Command type */
typedef uint8_t  ErrorCode_t; /**< Error code type */
typedef uint32_t CRC_t;       /**< CRC type */
typedef uint16_t Length_t;    /**< Length type */

/******************************************************************************/
/* Static Variables                                                           */
/******************************************************************************/
static BootloaderState_t currentState = BOOTLOADER_STATE_NO_OPERATION; /**< State machine state */
static uint8_t commandBuffer[MAX_FRAME_SIZE];  /**< RX buffer */
static uint8_t responseBuffer[MAX_FRAME_SIZE]; /**< TX buffer */

/******************************************************************************/
/* Private Function Prototypes                                                */
/******************************************************************************/
void BootloaderInteface_vdRXCallback(void);                     /**< RX IRQ callback — state machine */
static BLIF_Status_t Bootloader_ReceiveHeader(void);            /**< Start async RX for header */
static BLIF_Status_t ProcessHeader(void);                       /**< RX payload+CRC based on LEN */
static BLIF_Status_t ProcessPayload(void);                      /**< Dispatch by CMD */
static BLIF_Status_t Process_EnterBootloader_Command(void);     /**< Handler for 0xB0 */
static BLIF_Status_t CheckCrc(Length_t PayloadLength);          /**< CRC validation */
static BLIF_Status_t SendNack(ErrorCode_t errorCode);           /**< Send NACK */
static BLIF_Status_t SendAck(uint8_t* payload, Length_t payloadSize); /**< Send ACK */
static void wait_busy(uint32_t count);                          /**< Busy-wait delay */

/******************************************************************************/
/* @brief Initialize bootloader interface (app side)                          */
/* @details Initializes HSERIAL (UART) and arms async RX for first header.    */
/*          Must be called once from app's main() after MCU init.             */
/* @param   None                                                              */
/* @return  BLIF_Status_t — BOOTLOADER_OK or HSERIAL init error               */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BLIF_Status_t Bootloader_Interface_init(void) {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;

  /* Initialize HSERIAL (UART) — uses BOOTLOADER_HSERIAL_CHANNEL (UART2) */
  HSERIAL_Status_t hserialStatus = HSERIAL_enuInit();
  if (hserialStatus != HSERIAL_OK) {
    retStatus = BOOTLOADER_HSERIAL_INIT_FAILED;
  } else {

    /* Arm first header reception — IRQ will drive the rest */
    currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
    retStatus = Bootloader_ReceiveHeader();
  }
  return retStatus;
}

/******************************************************************************/
/* @brief RX callback — app-side state machine (IRQ context)                  */
/* @details Two states: WAIT_FOR_HEADER validates SOF 0xAA, then receives    */
/*          payload+CRC; WAIT_FOR_PAYLOAD dispatches command and re-arms.    */
/* @param   None                                                              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void BootloaderInteface_vdRXCallback(void) {
  switch (currentState) {
  case BOOTLOADER_STATE_WAIT_FOR_HEADER:
    /* Validate SOF */
    if (commandBuffer[0] != FRAME_START_BYTE) {
      // Invalid start byte — discard and restart header RX
      BLIF_Status_t retStatus = Bootloader_ReceiveHeader();
      if (retStatus != BOOTLOADER_OK) {
        currentState = BOOTLOADER_STATE_ERROR;
      } else {
        currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
      }
    } else {
      BLIF_Status_t retStatus = ProcessHeader();
      if (retStatus != BOOTLOADER_OK) {
        currentState = BOOTLOADER_STATE_ERROR;
      } else {
        currentState = BOOTLOADER_STATE_WAIT_FOR_PAYLOAD;
      }
    }
    break;
  case BOOTLOADER_STATE_WAIT_FOR_PAYLOAD:
    /* Full packet received — dispatch */
    ProcessPayload();

    /* Re-arm for next packet */
    BLIF_Status_t retStatus = Bootloader_ReceiveHeader();
    if (retStatus != BOOTLOADER_OK) {
      currentState = BOOTLOADER_STATE_ERROR;
    } else {
      currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
    }
    break;
  default:
    currentState = BOOTLOADER_STATE_NO_OPERATION;
    break;
  }
}

/******************************************************************************/
/* @brief Start async RX for 4-byte header                                    */
/* @details Calls HSERIAL_enuReceiveBuffer() for HEADER_SIZE bytes.           */
/* @param   None                                                              */
/* @return  BLIF_Status_t — OK or ERROR                                       */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BLIF_Status_t Bootloader_ReceiveHeader() {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  HSERIAL_Status_t hserialStatus = HSERIAL_enuReceiveBuffer(
      BOOTLOADER_HSERIAL_CHANNEL, commandBuffer, HEADER_SIZE);

  if (hserialStatus != HSERIAL_OK) {
    retStatus = BOOTLOADER_ERROR;
  } else {
    retStatus = BOOTLOADER_OK;
  }

  return retStatus;
}

/******************************************************************************/
/* @brief Receive remaining payload+CRC based on LEN field                    */
/* @details Reads LEN from header (BE), requests LEN+CRC_SIZE bytes.          */
/* @param   None                                                              */
/* @return  BLIF_Status_t                                                     */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BLIF_Status_t ProcessHeader() {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  // Prepare to receive payload + CRC based on LEN
  HSERIAL_Status_t status = HSERIAL_enuReceiveBuffer(
      BOOTLOADER_HSERIAL_CHANNEL, &commandBuffer[HEADER_SIZE],
      (commandBuffer[LENGTH_INDEX_HIGH] << 8 |
       commandBuffer[LENGTH_INDEX_LOW]) +
          CRC_SIZE);
  if (status != HSERIAL_OK) {
    retStatus = BOOTLOADER_ERROR;
  } else {
    retStatus = BOOTLOADER_OK;
  }
  return retStatus;
}

/******************************************************************************/
/* @brief Dispatch packet by CMD code                                         */
/* @details Only 0xB0 is handled; others get NACK 0x01.                       */
/* @param   None                                                              */
/* @return  BLIF_Status_t                                                     */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BLIF_Status_t ProcessPayload() {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  Command_t command = commandBuffer[COMMAND_INDEX];
  switch (command) {
  case ENTER_BOOTLOADER_COMMAND:
    retStatus = Process_EnterBootloader_Command();
    break;
  default:
    SendNack(ERR_UNKNOWN_CMD); // Unknown command → NACK 0x01
    retStatus = BOOTLOADER_INVALID_COMMAND;
    break;
  }
  return retStatus;
}

/******************************************************************************/
/* @brief Handle ENTER_BOOTLOADER command (0xB0)                              */
/* @details Validates length (0) and CRC, writes marker to RAM, sends ACK,   */
/*          waits, then resets MCU. Bootloader will detect marker and stay    */
/*          active.                                                           */
/* @param   None                                                              */
/* @return  BLIF_Status_t (never returns on success — resets)                 */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BLIF_Status_t Process_EnterBootloader_Command() {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  Length_t payloadSize =
      commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
  if (payloadSize != ENTER_BOOTLOADER_PAYLOAD_SIZE) {
    SendNack(ERR_INVALID_LENGTH); // Length must be 0
    retStatus = BOOTLOADER_WRONG_LENGTH;
  } else {
    BLIF_Status_t retStatus = CheckCrc(payloadSize);
    if (retStatus != BOOTLOADER_OK) {
      SendNack(ERR_CRC_MISMATCH);
      retStatus = BOOTLOADER_CRC_MISMATCH;
    } else {
      /* Write marker to RAM — bootloader will see it after reset */
      uint32_t* bootloaderMarkerAddress = (uint32_t*)BOOTLOADER_MARKER_ADDRESS;
      *bootloaderMarkerAddress = BOOTLOADER_MARKER_VALUE;
      /* Send ACK (ERR_OK) before reset */
      uint8_t ackPayload[1] = {ERR_OK};
      SendAck(ackPayload, 1);
      wait_busy(1000000); // Allow UART to finish TX
      System_Reset(); // Reset into bootloader
      retStatus = BOOTLOADER_OK;
    }
  }
  return retStatus;
}

/******************************************************************************/
/* @brief Send NACK response                                                  */
/* @details Packet: [0xAA | 0x1F | 0x0001 | errCode | CRC BE]                */
/* @param   errorCode: Error byte                                            */
/* @return  BLIF_Status_t                                                     */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BLIF_Status_t SendNack(ErrorCode_t errorCode) {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  uint8_t responsePayloadSize = 1;      // err code byte
  responseBuffer[0] = FRAME_START_BYTE; // Start byte
  responseBuffer[1] = FRAME_NACK_BYTE;  // NACK byte
  // length bytes (BE: 0x0001)
  responseBuffer[2] = 0x00;
  responseBuffer[3] = 0x01;

  responseBuffer[4] = errorCode;
  // Calculate CRC over SOF+NACK+LEN+errCode
  CRC_t responseCRC =
      CRC_Calculate_Bytes(responseBuffer, HEADER_SIZE + responsePayloadSize);
  responseBuffer[HEADER_SIZE + responsePayloadSize] =
      (responseCRC >> 24) & 0xFF;
  responseBuffer[HEADER_SIZE + responsePayloadSize + 1] =
      (responseCRC >> 16) & 0xFF;
  responseBuffer[HEADER_SIZE + responsePayloadSize + 2] =
      (responseCRC >> 8) & 0xFF;
  responseBuffer[HEADER_SIZE + responsePayloadSize + 3] =
      (responseCRC >> 0) & 0xFF;
  HSERIAL_Status_t hserialStatus =
      HSERIAL_enuTransmitBuffer(BOOTLOADER_HSERIAL_CHANNEL, responseBuffer,
                                HEADER_SIZE + responsePayloadSize + CRC_SIZE);
  if (hserialStatus != HSERIAL_OK) {
    retStatus = BOOTLOADER_ERROR_TRANSMIT;
  } else {
    retStatus = BOOTLOADER_OK;
  }
  return retStatus;
}

/******************************************************************************/
/* @brief Send ACK response with payload                                      */
/* @details Packet: [0xAA | 0x79 | LEN BE | payload | CRC BE]                */
/* @param   payload: Payload bytes (first byte = ERR_OK)                      */
/* @param   payloadSize: Payload length                                       */
/* @return  BLIF_Status_t                                                     */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BLIF_Status_t SendAck(uint8_t *payload, Length_t payloadSize) {
  BLIF_Status_t retStatus = BOOTLOADER_NOT_OK;
  responseBuffer[0] = FRAME_START_BYTE; // Start byte
  responseBuffer[1] = FRAME_ACK_BYTE;   // ACK byte
  // length bytes (BE)
  responseBuffer[2] = (payloadSize >> 8) & 0xFF;
  responseBuffer[3] = payloadSize & 0xFF;

  // Copy payload
  for (Length_t i = 0; i < payloadSize; i++) {
    responseBuffer[4 + i] = payload[i];
  }

  // Calculate CRC over SOF+ACK+LEN+payload
  CRC_t responseCRC =
      CRC_Calculate_Bytes(responseBuffer, HEADER_SIZE + payloadSize);
  responseBuffer[4 + payloadSize] = (responseCRC >> 24) & 0xFF;
  responseBuffer[4 + payloadSize + 1] = (responseCRC >> 16) & 0xFF;
  responseBuffer[4 + payloadSize + 2] = (responseCRC >> 8) & 0xFF;
  responseBuffer[4 + payloadSize + 3] = (responseCRC >> 0) & 0xFF;

  HSERIAL_Status_t hserialStatus =
      HSERIAL_enuTransmitBuffer(BOOTLOADER_HSERIAL_CHANNEL, responseBuffer,
                                HEADER_SIZE + payloadSize + CRC_SIZE);
  if (hserialStatus != HSERIAL_OK) {
    retStatus = BOOTLOADER_ERROR_TRANSMIT;
  } else {
    retStatus = BOOTLOADER_OK;
  }
  return retStatus;
}

/******************************************************************************/
/* @brief Validate CRC32 of received packet                                   */
/* @details Extracts received CRC (last 4B, BE) and compares with calculated */
/*          CRC over header+payload.                                          */
/* @param   PayloadLength: LEN field value                                    */
/* @return  BLIF_Status_t — OK or CRC_MISMATCH                                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BLIF_Status_t CheckCrc(Length_t PayloadLength){
    uint32_t receivedCRC = commandBuffer[HEADER_SIZE + PayloadLength]     << 24  | 
                ((uint32_t)commandBuffer[HEADER_SIZE + PayloadLength + 1] << 16) | 
                ((uint32_t)commandBuffer[HEADER_SIZE + PayloadLength + 2] << 8)  | 
                ((uint32_t)commandBuffer[HEADER_SIZE + PayloadLength + 3]);

                            // Calculate CRC over header and payload
    CRC_t calculatedCRC = CRC_Calculate_Bytes(&commandBuffer[0], HEADER_SIZE + PayloadLength);

    if(receivedCRC != calculatedCRC){
        return BOOTLOADER_CRC_MISMATCH;
    }else{
        return BOOTLOADER_OK;   
    }
}



/******************************************************************************/
/* @brief Simple busy-wait delay                                              */
/* @details Used to allow ACK transmission before System_Reset().             */
/* @param   count: Loop iterations                                            */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static void wait_busy(uint32_t count){
    volatile uint32_t i;
    for(i = 0; i < count; i++);
}
