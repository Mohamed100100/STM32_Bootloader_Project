/******************************************************************************/
/* @file    bootloader.c                                                     */
/* @author  Eng.Gemy                                                         */
/* @brief   Bootloader Core Implementation — STM32F401CC UART Bootloader     */
/* @details Implements the full bootloader protocol and Flash operations:     */
/*                                                                            */
/*          Protocol:                                                         */
/*            [SOF 0xAA (1B) | CMD (1B) | LEN BE (2B) | DATA 0-256B | CRC BE 4B]*/
/*            CRC = STM32 HW compatible (LE word packing, poly 0x04C11DB7)   */
/*                                                                            */
/*          Supported Commands:                                               */
/*            0x01 GET_VERSION, 0x43 ERASE_SECTOR, 0x44 MASS_ERASE,           */
/*            0x11 READ_MEMORY, 0x21 WRITE_MEMORY, 0x51 JUMP_TO_ADDRESS,      */
/*            0x65 ACTIVATE_APPLICATION                                       */
/*                                                                            */
/*          State Machine (IRQ-driven):                                       */
/*            WAIT_FOR_HEADER (4B) → WAIT_FOR_PAYLOAD (LEN+CRC) → Process     */
/*          Uses HSERIAL (UART) for TX/RX, CRC peripheral for checksum,       */
/*          and FLASH driver for erase/program/read.                          */
/*                                                                            */
/*          Response Format (MCU → Host):                                     */
/*            [SOF 0xAA | ACK 0x79/NACK 0x1F | LEN BE | ERR+Payload | CRC BE] */
/* @date    2024                                                             */
/* @version 2.1.3                                                            */
/******************************************************************************/

#include "MCAL/CRC_Driver/crc.h"
#include "HAL/MCU_Driver/mcu.h"
#include "MCAL/FLASH_Driver/flash.h"
#include "HAL/HSERIAL_Driver/hserial.h"
#include "MCAL/util.h"
#include "APP/bootloader.h"

/******************************************************************************/
/* Protocol Constants — Packet Framing                                        */
/******************************************************************************/
#define FRAME_START_BYTE       (0xAA)  /**< SOF — Start of Frame marker */
#define FRAME_ACK_BYTE        (0x79)  /**< ACK — positive response */
#define FRAME_NACK_BYTE       (0x1F)  /**< NACK — negative response (error) */

#define HEADER_SIZE            (4)    /**< Header = SOF(1) + CMD(1) + LEN(2) */
#define MAX_PAYLOAD_SIZE      (256)   /**< Maximum DATA field size */
#define CRC_SIZE               (4)    /**< CRC32 size in bytes */
#define MAX_FRAME_SIZE        (HEADER_SIZE + MAX_PAYLOAD_SIZE + CRC_SIZE) /**< Max total packet size (264B) */
#define COMMAND_INDEX         (1)    /**< Index of CMD byte in commandBuffer */
#define LENGTH_INDEX_HIGH     (2)    /**< Index of LEN high byte (BE) */
#define LENGTH_INDEX_LOW      (3)    /**< Index of LEN low byte (BE) */
#define ADDRESS_LENGTH        (4)    /**< Address field length in WRITE payload */

/******************************************************************************/
/* Command Codes — Host → Bootloader                                         */
/******************************************************************************/
#define GET_VERSION_COMMAND     (0x01) /**< Get bootloader version */
#define GET_CHIP_ID_COMMAND     (0x02) /**< Get MCU chip ID (not implemented, reserved) */
#define GET_COMMANDS_LIST       (0x03) /**< Get supported commands list (reserved) */
#define ERASE_SECTOR_COMMAND    (0x43) /**< Erase single Flash sector */
#define MASS_ERASE_COMMAND      (0x44) /**< Mass erase entire Flash */
#define READ_MEMORY_COMMAND     (0x11) /**< Read Flash/RAM memory */
#define WRITE_MEMORY_COMMAND    (0x21) /**< Write Flash memory */
#define JUMP_TO_ADDRESS_COMMAND (0x51) /**< Jump to application address */
#define ACTIVATE_APPLICATION_COMMAND (0x65) /**< Activate app — write AppInfo metadata */

/******************************************************************************/
/* Expected Payload Sizes — for length validation                             */
/******************************************************************************/
#define GET_VERSION_PAYLOAD_SIZE   (0)   /**< GET_VERSION has no payload */
#define ERASE_SECTOR_PAYLOAD_SIZE  (1)   /**< ERASE: 1 byte sector number */
#define MASS_ERASE_PAYLOAD_SIZE    (0)   /**< MASS_ERASE has no payload */
#define READ_MEMORY_PAYLOAD_SIZE   (6)   /**< READ: 4B address + 2B length */
#define WRITE_MEMORY_PAYLOAD_MIN_SIZE  (4) /**< WRITE: at least 4B address */
#define JUMP_TO_ADDRESS_PAYLOAD_SIZE (4) /**< JUMP: 4B address */
#define ACTIVATE_APPLICATION_PAYLOAD_SIZE (9) /**< ACTIVATE: 4B size + 4B addr + 1B sectors */

/******************************************************************************/
/* Bootloader Version                                                         */
/******************************************************************************/
#define BOOTLOADER_MINOR_VERSION    (0x01) /**< Minor version */
#define BOOTLOADER_MAJOR_VERSION    (0x02) /**< Major version */
#define BOOTLOADER_BATCH_VERSION    (0x03) /**< Patch version — combined as 2.1.3 */

/******************************************************************************/
/* AppInfo Offsets — relative to APP_META base (0x08008000)                  */
/* AppInfo struct is at offset 0x194 after vector table (404 bytes reserved) */
/******************************************************************************/
#define MAGIC_NUMBER_OFFSET        (APP_INFO_OFFSET+0)  /**< Offset of magicNumber field */
#define APP_START_ADDRESS_OFFSET   (APP_INFO_OFFSET+4)  /**< Offset of appStartAddress field */
#define APP_SIZE_OFFSET            (APP_INFO_OFFSET+8)  /**< Offset of appSize field */
#define USED_SECTORS_OFFSET       (APP_INFO_OFFSET+12) /**< Offset of usedSectors field */

/******************************************************************************/
/* Error Codes — sent in NACK or ACK payload first byte                      */
/******************************************************************************/
#define ERR_OK                 (0x00) /**< Success */
#define ERR_UNKNOWN_CMD        (0x01) /**< Unknown command code */
#define ERR_INVALID_LENGTH     (0x02) /**< Payload length mismatch */
#define ERR_CRC_MISMATCH       (0x03) /**< CRC32 mismatch */
#define ERR_INVALID_SECTOR     (0x0B) /**< Invalid sector number */
#define ERR_FLASH_LOCKED       (0x0D) /**< Flash is locked / unlock failed */

/******************************************************************************/
/* Flash Metadata Sector — stores jump address for JUMP command              */
/******************************************************************************/
#define META_DATA_SECTOR      (FLASH_SECTOR_2) /**< Sector 2 (0x08008000) for metadata */
extern uint32_t __app_meta_start;              /**< Linker symbol — start of APP_META (0x08008000) */


/******************************************************************************/
/* Type Definitions                                                           */
/******************************************************************************/
typedef uint8_t  Command_t;   /**< Command code type */
typedef uint16_t Length_t;    /**< Payload length type */
typedef uint32_t CRC_t;       /**< CRC32 type */
typedef uint8_t  ErrorCode_t; /**< Error code type */

/**
 * @brief Bootloader state machine states
 * @details Controls IRQ callback flow in Bootloader_vdRXCallback()
 */
typedef enum {
    BOOTLOADER_STATE_NO_OPERATION = 0,    /**< Idle / not started */
    BOOTLOADER_STATE_WAIT_FOR_HEADER,     /**< Waiting for 4B header (SOF+CMD+LEN) */
    BOOTLOADER_STATE_WAIT_FOR_PAYLOAD,    /**< Waiting for DATA+CRC (LEN+4 bytes) */
    BOOTLOADER_STATE_PROCESS_HEADER,      /**< Processing header (unused) */
    BOOTLOADER_STATE_ERROR,               /**< Error state */
} BootloaderState_t;

/******************************************************************************/
/* Static Variables                                                           */
/******************************************************************************/
static BootloaderState_t currentState = BOOTLOADER_STATE_NO_OPERATION; /**< Current state machine state */
static uint8_t commandBuffer[MAX_FRAME_SIZE];  /**< RX buffer — incoming packet */
static uint8_t responseBuffer[MAX_FRAME_SIZE]; /**< TX buffer — outgoing response */

/******************************************************************************/
/* Private Function Prototypes                                                */
/******************************************************************************/
void Bootloader_vdTXCallback(void);  /**< TX complete callback (HSERIAL) */
void Bootloader_vdRXCallback(void);  /**< RX complete callback — state machine driver */
static BootloaderStatus_t Bootloader_ReceiveHeader(void);   /**< Start async RX for 4B header */
static BootloaderStatus_t ProcessHeader(void);              /**< Validate SOF, start RX for payload+CRC */
static BootloaderStatus_t ProcessPayload(void);             /**< Dispatch command to handler based on CMD */
static BootloaderStatus_t Process_GetVersion_Command(void); /**< Handler for 0x01 GET_VERSION */
BootloaderStatus_t SendNack(ErrorCode_t errorCode);         /**< Send NACK response */
BootloaderStatus_t SendAck(uint8_t *payload, Length_t payloadSize); /**< Send ACK response with payload */
static BootloaderStatus_t Process_EraseSector_Command(void);/**< Handler for 0x43 ERASE_SECTOR */
static BootloaderStatus_t CheckCrc(Length_t PayloadLength); /**< Validate CRC32 of received packet */
static BootloaderStatus_t Process_MassErase_Command(void);  /**< Handler for 0x44 MASS_ERASE */
static BootloaderStatus_t Process_ReadMemory_Command(void); /**< Handler for 0x11 READ_MEMORY */
static BootloaderStatus_t Process_WriteMemory_Command(void);/**< Handler for 0x21 WRITE_MEMORY */
static BootloaderStatus_t Process_JumpToAddress_Command(void); /**< Handler for 0x51 JUMP */
static BootloaderStatus_t Process_ActivateApplication_Command(void); /**< Handler for 0x65 ACTIVATE */
static void wait_busy(uint32_t count);                      /**< Simple busy-wait delay */

/******************************************************************************/
/* @brief Initialize bootloader hardware                                      */
/* @details Initializes MCU clocks (RCC via MCU_Configs) and HSERIAL (UART).  */
/*          Must be called once from main() before Bootloader_Start().        */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — BOOTLOADER_OK or MCU/HSERIAL init failure   */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Bootloader_Init(void){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    /* Initialize MCU clocks and peripherals */
    MCU_Status_t mcuStatus = MCU_enuInit((MCU_Config_t *)&MCU_Configs);
    if(mcuStatus != MCU_OK){
        retStatus = BOOTLOADER_MCU_INIT_FAILED;
    }else{
        /* Initialize HSERIAL (UART) for bootloader communication */
        HSERIAL_Status_t hserialStatus = HSERIAL_enuInit();
        if(hserialStatus != HSERIAL_OK){
            retStatus = BOOTLOADER_HSERIAL_INIT_FAILED;
        }else{
            retStatus = BOOTLOADER_OK;
        }
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Start bootloader main loop (blocking, never returns)                */
/* @details Starts async RX for header, sets state to WAIT_FOR_HEADER, then   */
/*          enters infinite loop. All work is done in Bootloader_vdRXCallback */
/*          IRQ handler.                                                       */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void Bootloader_Start(void){
    BootloaderStatus_t retStatus = Bootloader_ReceiveHeader();
    if(retStatus != BOOTLOADER_OK){
        currentState = BOOTLOADER_STATE_ERROR;
    }else{
        currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
    }
    while(1){}          
}



/******************************************************************************/
/* @brief TX complete callback — called by HSERIAL when transmission finishes */
/* @details Currently unused (no post-TX action needed). Could be used for   */
/*          flow control or LED indication.                                    */
/* @param   None                                                              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void Bootloader_vdTXCallback(void){
    // Transmission complete callback implementation
}

/******************************************************************************/
/* @brief RX complete callback — main state machine driver (IRQ context)      */
/* @details Called by HSERIAL when requested bytes are received. Implements   */
/*          two-state machine:                                                 */
/*            WAIT_FOR_HEADER  — validate SOF, then receive payload+CRC       */
/*            WAIT_FOR_PAYLOAD — dispatch command, then wait for next header  */
/* @param   None                                                              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void Bootloader_vdRXCallback(void){ 
    switch(currentState){
        case BOOTLOADER_STATE_WAIT_FOR_HEADER:
            /* Check SOF — must be 0xAA */
            if(commandBuffer[0] != FRAME_START_BYTE){
                /* Invalid start byte — discard and restart header RX */
                BootloaderStatus_t retStatus = Bootloader_ReceiveHeader();
                if(retStatus != BOOTLOADER_OK){
                    currentState = BOOTLOADER_STATE_ERROR;
                }else{
                    currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
                }                
            }else{
                /* Valid SOF — parse length and receive remaining bytes */
                BootloaderStatus_t retStatus = ProcessHeader();
                if(retStatus != BOOTLOADER_OK){
                    currentState = BOOTLOADER_STATE_ERROR;
                }else{
                    currentState = BOOTLOADER_STATE_WAIT_FOR_PAYLOAD;
                }
            }
            break;
        case BOOTLOADER_STATE_WAIT_FOR_PAYLOAD:
            /* Full packet received — dispatch to command handler */
            ProcessPayload();

            /* Re-arm for next packet — wait for next header */
            BootloaderStatus_t retStatus = Bootloader_ReceiveHeader();
            if(retStatus != BOOTLOADER_OK){
                currentState = BOOTLOADER_STATE_ERROR;
            }else{
                currentState = BOOTLOADER_STATE_WAIT_FOR_HEADER;
            }  
            break;
        default:
            /* Unexpected state — reset to idle */
            currentState = BOOTLOADER_STATE_NO_OPERATION;
            break;
    }

}

/******************************************************************************/
/* @brief Start async reception of 4-byte header (SOF+CMD+LEN)                */
/* @details Calls HSERIAL_enuReceiveBuffer() to receive HEADER_SIZE bytes     */
/*          into commandBuffer[0..3]. Completion triggers RX callback.        */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — BOOTLOADER_OK or BOOTLOADER_ERROR            */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t Bootloader_ReceiveHeader(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    HSERIAL_Status_t hserialStatus = HSERIAL_enuReceiveBuffer(BOOTLOADER_HSERIAL_CHANNEL, commandBuffer, HEADER_SIZE);

    if(hserialStatus != HSERIAL_OK){
        retStatus    =  BOOTLOADER_ERROR;
    }else{
        retStatus    = BOOTLOADER_OK;
    }

    return retStatus;   
}

/******************************************************************************/
/* @brief Process received header and start payload+CRC reception             */
/* @details Reads LEN from commandBuffer[2..3] (BE), then requests            */
/*          (LEN + CRC_SIZE) more bytes into commandBuffer[4..].             */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — BOOTLOADER_OK or BOOTLOADER_ERROR            */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t ProcessHeader(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    // Prepare to receive payload + CRC based on LEN field
    HSERIAL_Status_t status = HSERIAL_enuReceiveBuffer(BOOTLOADER_HSERIAL_CHANNEL, &commandBuffer[HEADER_SIZE], (commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW])+ CRC_SIZE);
    if(status != HSERIAL_OK){
        retStatus = BOOTLOADER_ERROR;
    }else{
        retStatus = BOOTLOADER_OK;
    }
    return retStatus;
}


/******************************************************************************/
/* @brief Dispatch received packet to command handler based on CMD byte       */
/* @details Switches on commandBuffer[COMMAND_INDEX] and calls the matching  */
/*          Process_*_Command() handler. Unknown commands get NACK 0x01.     */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — handler result or INVALID_COMMAND            */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t ProcessPayload(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Command_t command = commandBuffer[COMMAND_INDEX];
    switch (command)
    {
        case GET_VERSION_COMMAND:
            retStatus = Process_GetVersion_Command();
            break;
        case ERASE_SECTOR_COMMAND:
            retStatus = Process_EraseSector_Command();
            break;
        case MASS_ERASE_COMMAND:
            retStatus = Process_MassErase_Command();
            break;
        case READ_MEMORY_COMMAND:
            retStatus = Process_ReadMemory_Command();
            break;
        case WRITE_MEMORY_COMMAND:
            retStatus = Process_WriteMemory_Command();
            break;
        case JUMP_TO_ADDRESS_COMMAND:
            retStatus = Process_JumpToAddress_Command();
            break;

        case ACTIVATE_APPLICATION_COMMAND:
            retStatus = Process_ActivateApplication_Command();
            break;
        default:
            /* Unknown command — send NACK with ERR_UNKNOWN_CMD (0x01) */
            SendNack(ERR_UNKNOWN_CMD);
            retStatus = BOOTLOADER_INVALID_COMMAND;
            break;
    }
    return retStatus;
}


/**
 * @brief Bootloader Response Packet Format
 * @details
 * ┌──────┬──────────┬────────┬─────────────────────────┬────────────────┐
 * │ SOF  │ ACK/NACK │ LENGTH │         DATA            │      CRC       │
 * │ 1B   │    1B    │   2B   │       0-256B            │      4B        │
 * │ 0xAA │ 0x79/0x1F│   BE   │  ErrorCode + Payload    │    CRC32 BE    │
 * └──────┴──────────┴────────┴─────────────────────────┴────────────────┘
 *
 * ┌─────────────────────────────────────────────────────────────────────────┐
 * │                       RESPONSE PACKET EXAMPLE (GET_VERSION)             │
 * ├──────┬──────────┬────────┬─────────────────────────┬────────────────────┤
 * │ SOF  │ ACK/NACK │ LENGTH │         DATA            │        CRC         │
 * │ 0xAA │   0x79   │  0x04  │ 0x00 0x01 0x00 0x00     │     0xXXXX         │
 * │      │          │        │ ERR  MAJ  MIN  PATCH    │                    │
 * ├──────┴──────────┴────────┴─────────────────────────┼────────────────────┤
 * │                                                    │                    │
 * │ ◄──────────── CRC CALCULATED ON ─────────────────► │ ◄── CRC VALUE ───► │
 * │                                                    │                    │
 * │         (SOF + CMD + LENGTH + DATA)                │    (Result)        │
 * │                                                    │                    │
 * └────────────────────────────────────────────────────┴────────────────────┘
 *
 * NACK Example:
 * ┌──────┬──────┬────────┬────────────┬──────┐
 * │ 0xAA │ 0x1F │ 0x0001 │ Error Code │ CRC  │
 * └──────┴──────┴────────┴────────────┴──────┘
 */

/******************************************************************************/
/* @brief Handle GET_VERSION command (0x01)                                   */
/* @details Validates payload size (must be 0) and CRC, then responds with   */
/*          ACK containing [ERR_OK, MAJOR, MINOR, PATCH] (2.1.3).             */
/* @param   None (reads global commandBuffer)                                 */
/* @return  BootloaderStatus_t — OK, WRONG_LENGTH, CRC_MISMATCH, or TX error */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t Process_GetVersion_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != GET_VERSION_PAYLOAD_SIZE){
        /* Invalid payload size — expected 0 */
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Build ACK payload: [ERR_OK, MAJOR, MINOR, PATCH] */
            Length_t responsePayloadSize = 4;
            uint8_t responsePayload[] = {
                ERR_OK,
                BOOTLOADER_MAJOR_VERSION,
                BOOTLOADER_MINOR_VERSION,
                BOOTLOADER_BATCH_VERSION
            };
            retStatus = SendAck(responsePayload, responsePayloadSize);
        }
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Handle ERASE_SECTOR command (0x43)                                  */
/* @details Payload: 1 byte sector number. Validates CRC, unlocks Flash,     */
/*          erases the sector, re-locks, and sends ACK/NACK.                 */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — result code                                  */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t Process_EraseSector_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != ERASE_SECTOR_PAYLOAD_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        uint8_t sectorNumber = commandBuffer[HEADER_SIZE];
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Unlock Flash, erase sector, re-lock */
            Flash_ErrorStatus_t flashStatus = Flash_Unlock();
            if(flashStatus != FLASH_OK){
                SendNack(ERR_FLASH_LOCKED);
                retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
            }else{

                flashStatus = Flash_EraseSector((Flash_Sector_t)sectorNumber);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_INVALID_SECTOR);
                    retStatus = BOOTLOADER_ERROR;
                }else{
                    flashStatus = Flash_Lock();
                    if(flashStatus != FLASH_OK){
                        SendNack(ERR_FLASH_LOCKED);
                        retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
                    }else{
                        /* Success — send ACK with ERR_OK */
                        Length_t responsePayloadSize = 1;
                        uint8_t responsePayload[] = {
                            ERR_OK,
                        };
                        retStatus = SendAck(responsePayload, responsePayloadSize);
                    }
                }     
            }
        }     
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Handle MASS_ERASE command (0x44)                                    */
/* @details No payload. Erases all Flash sectors (0-7) — WARNING: bricks     */
/*          device if bootloader is erased; needs ST-Link to recover.         */
/* @param   None                                                              */
/* @return  BootloaderStatus_t                                                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Process_MassErase_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != MASS_ERASE_PAYLOAD_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Unlock, mass erase, re-lock */
            Flash_ErrorStatus_t flashStatus = Flash_Unlock();
            if(flashStatus != FLASH_OK){
                SendNack(ERR_FLASH_LOCKED);
                retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
            }else{

                flashStatus = Flash_MassErase();
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_INVALID_SECTOR);
                    retStatus = BOOTLOADER_ERROR;
                }else{
                    flashStatus = Flash_Lock();
                    if(flashStatus != FLASH_OK){
                        SendNack(ERR_FLASH_LOCKED);
                        retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
                    }else{
                        Length_t responsePayloadSize = 1;
                        uint8_t responsePayload[] = {
                            ERR_OK,
                        };
                        retStatus = SendAck(responsePayload, responsePayloadSize);
                    }
                }     
            }
        }     
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Handle READ_MEMORY command (0x11)                                   */
/* @details Payload: 4B address (BE) + 2B length (BE, 1-256). Reads memory    */
/*          and returns data in ACK payload: [ERR_OK + data bytes].           */
/* @param   None                                                              */
/* @return  BootloaderStatus_t                                                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Process_ReadMemory_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != READ_MEMORY_PAYLOAD_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Parse address (BE) and length (BE) */
            uint8_t* readAddress = (uint8_t*)((commandBuffer[HEADER_SIZE] << 24) | (commandBuffer[HEADER_SIZE + 1] << 16) | 
                                   (commandBuffer[HEADER_SIZE + 2] << 8) | commandBuffer[HEADER_SIZE + 3]);
            Length_t ReadLength = commandBuffer[HEADER_SIZE + 4] << 8 | commandBuffer[HEADER_SIZE + 5];
            /* Build response: [ERR_OK + memory data] */
            Length_t responsePayloadSize = 1+ReadLength;
            uint8_t responsePayload[responsePayloadSize];
            responsePayload[0] = ERR_OK;
            for(Length_t i = 0; i < ReadLength; i++){
                responsePayload[1 + i] = readAddress[i];
            }
            retStatus = SendAck(responsePayload, responsePayloadSize);
        }     
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Handle WRITE_MEMORY command (0x21)                                  */
/* @details Payload: 4B address (BE) + 0-252B data. Programs Flash byte-by-   */
/*          byte after unlocking. Fails if Flash is locked.                   */
/* @param   None                                                              */
/* @return  BootloaderStatus_t                                                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Process_WriteMemory_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize < WRITE_MEMORY_PAYLOAD_MIN_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Parse target address (BE) and data length */
            uint8_t* writeAddress = (uint8_t*)((commandBuffer[HEADER_SIZE] << 24) | (commandBuffer[HEADER_SIZE + 1] << 16) | 
                                    (commandBuffer[HEADER_SIZE + 2] << 8) | commandBuffer[HEADER_SIZE + 3]);
            Length_t writeDataLength = payloadSize - WRITE_MEMORY_PAYLOAD_MIN_SIZE;
            /* Unlock Flash and program bytes */
            Flash_ErrorStatus_t flashStatus = Flash_Unlock();
            if(flashStatus != FLASH_OK){
                SendNack(ERR_FLASH_LOCKED);
                retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
            }else{

                
                for(Length_t i = 0; i < writeDataLength; i++){
                    flashStatus = Flash_ProgramByte((uint32_t)(writeAddress + i), commandBuffer[HEADER_SIZE + ADDRESS_LENGTH + i]);
                    if(flashStatus != FLASH_OK){
                        SendNack(ERR_FLASH_LOCKED);
                        retStatus = BOOTLOADER_ERROR;
                        break;
                    }
                }
                flashStatus = Flash_Lock();
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
                }else{
                    if(retStatus != BOOTLOADER_ERROR){
                        /* Success — ACK */
                        Length_t responsePayloadSize = 1;
                        uint8_t responsePayload[] = {
                            ERR_OK,
                        };
                        retStatus = SendAck(responsePayload, responsePayloadSize);
                    }
                }
            }
        }
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Handle JUMP_TO_ADDRESS command (0x51)                               */
/* @details Payload: 4B address (BE). Erases META_DATA_SECTOR, writes jump   */
/*          address to __app_meta_start, sends ACK, then resets MCU.         */
/* @param   None                                                              */
/* @return  BootloaderStatus_t (never returns on success — resets)            */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t Process_JumpToAddress_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != JUMP_TO_ADDRESS_PAYLOAD_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Parse jump address (BE) */
            uint32_t jumpAddress =  (commandBuffer[HEADER_SIZE] << 24) | (commandBuffer[HEADER_SIZE + 1] << 16) |
                                    (commandBuffer[HEADER_SIZE + 2] << 8)  | commandBuffer[HEADER_SIZE + 3];

            Flash_ErrorStatus_t flashStatus = Flash_Unlock();
            if(flashStatus != FLASH_OK){
                SendNack(ERR_FLASH_LOCKED);
                retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
            }else{
                /* Erase metadata sector then write jump address */
                flashStatus = Flash_EraseSector(META_DATA_SECTOR);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR;
                }else{

                    flashStatus = Flash_ProgramWord((uint32_t)(&__app_meta_start), jumpAddress);
                    if(flashStatus != FLASH_OK){
                        SendNack(ERR_FLASH_LOCKED);
                        retStatus = BOOTLOADER_ERROR;
                    }
                    flashStatus = Flash_Lock();
                    if(flashStatus != FLASH_OK){
                        SendNack(ERR_FLASH_LOCKED);
                        retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
                    }else{
                        uint8_t responsePayload[] = {
                            ERR_OK,
                        };
                        Length_t responsePayloadSize = 1;
                        retStatus = SendAck(responsePayload, responsePayloadSize);
                        wait_busy(1000);
                        System_Reset(); // Reset to jump to new address
                    }
                }
            }
            retStatus = BOOTLOADER_OK;
        }     
    }
    return retStatus;
}


/******************************************************************************/
/* @brief Handle ACTIVATE_APPLICATION command (0x65)                          */
/* @details Payload: 4B appSize (BE) + 4B startAddress (BE) + 1B usedSectors.*/
/*          Writes AppInfo (magic, addr, size, sectors) to Flash at offsets  */
/*          MAGIC_NUMBER_OFFSET etc. Next boot will validate and jump to app.*/
/* @param   None                                                              */
/* @return  BootloaderStatus_t                                                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Process_ActivateApplication_Command(){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    Length_t payloadSize = commandBuffer[LENGTH_INDEX_HIGH] << 8 | commandBuffer[LENGTH_INDEX_LOW];
    if(payloadSize != ACTIVATE_APPLICATION_PAYLOAD_SIZE){
        SendNack(ERR_INVALID_LENGTH);
        retStatus = BOOTLOADER_WRONG_LENGTH;
    }else{
        BootloaderStatus_t retStatus = CheckCrc(payloadSize);
        if(retStatus != BOOTLOADER_OK){
            SendNack(ERR_CRC_MISMATCH);
            retStatus = BOOTLOADER_CRC_MISMATCH;
        }else{
            /* Parse activation payload (all BE) */
            uint32_t appSize = (commandBuffer[HEADER_SIZE    ] << 24) | (commandBuffer[HEADER_SIZE + 1] << 16) |
                               (commandBuffer[HEADER_SIZE + 2] << 8)  | (commandBuffer[HEADER_SIZE + 3]      );
            uint32_t appstartAddress =  (commandBuffer[HEADER_SIZE + 4] << 24) | (commandBuffer[HEADER_SIZE + 5] << 16) |
                                        (commandBuffer[HEADER_SIZE + 6] << 8)  | (commandBuffer[HEADER_SIZE + 7]);
            uint8_t usedSectors = commandBuffer[HEADER_SIZE + 8];

            Flash_ErrorStatus_t flashStatus = Flash_Unlock();
            if(flashStatus != FLASH_OK){
                SendNack(ERR_FLASH_LOCKED);
                retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
            }else{
                AppInfo_t* appInfo = (AppInfo_t*)(appstartAddress);
                (void)appInfo; // Suppress unused warning — kept for debugging
                /* Write AppInfo fields sequentially to Flash */
                flashStatus = Flash_ProgramWord((uint32_t)(appstartAddress + MAGIC_NUMBER_OFFSET), MAGIC_NUMBER);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR;
                }
                flashStatus = Flash_ProgramWord((uint32_t)(appstartAddress + APP_START_ADDRESS_OFFSET), appstartAddress);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR;
                }
                flashStatus = Flash_ProgramWord((uint32_t)(appstartAddress + APP_SIZE_OFFSET), appSize);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR;
                }
                flashStatus = Flash_ProgramByte((uint32_t)(appstartAddress + USED_SECTORS_OFFSET), usedSectors);
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR;
                }
                flashStatus = Flash_Lock();
                if(flashStatus != FLASH_OK){
                    SendNack(ERR_FLASH_LOCKED);
                    retStatus = BOOTLOADER_ERROR_FLASH_LOCKED;
                }else{
                    uint8_t responsePayload[] = {
                        ERR_OK,
                    };
                    Length_t responsePayloadSize = 1;
                    retStatus = SendAck(responsePayload, responsePayloadSize);
                }
            }



            retStatus = BOOTLOADER_OK;
        }     
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Send NACK response with error code                                  */
/* @details Builds packet: [SOF 0xAA | NACK 0x1F | LEN 0x0001 | errCode | CRC]*/
/*          CRC covers SOF+NACK+LEN+errCode. Sends via HSERIAL.               */
/* @param   errorCode: Error code (e.g., ERR_CRC_MISMATCH 0x03)               */
/* @return  BootloaderStatus_t — OK or TRANSMIT error                         */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t SendNack(ErrorCode_t errorCode){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    uint8_t responsePayloadSize = 1;        // err code byte
    responseBuffer[0] = FRAME_START_BYTE;   // Start byte
    responseBuffer[1] = FRAME_NACK_BYTE;    // NACK byte
    // length bytes (BE: 0x0001)
    responseBuffer[2] = 0x00;
    responseBuffer[3] = 0x01; 

    responseBuffer[4] = errorCode;
    // Calculate CRC over SOF+NACK+LEN+payload
    CRC_t responseCRC = CRC_Calculate_Bytes(responseBuffer, HEADER_SIZE + responsePayloadSize);
    responseBuffer[HEADER_SIZE + responsePayloadSize]     = (responseCRC >> 24) & 0xFF;
    responseBuffer[HEADER_SIZE + responsePayloadSize + 1] = (responseCRC >> 16) & 0xFF;
    responseBuffer[HEADER_SIZE + responsePayloadSize + 2] = (responseCRC >> 8)  & 0xFF;
    responseBuffer[HEADER_SIZE + responsePayloadSize + 3] = (responseCRC >> 0)  & 0xFF;
    HSERIAL_Status_t hserialStatus = HSERIAL_enuTransmitBuffer(BOOTLOADER_HSERIAL_CHANNEL, responseBuffer, HEADER_SIZE + responsePayloadSize + CRC_SIZE);
    if(hserialStatus != HSERIAL_OK){
        retStatus = BOOTLOADER_ERROR_TRANSMIT;
    }else{
        retStatus = BOOTLOADER_OK;
    }
    return retStatus;
}

/******************************************************************************/
/* @brief Send ACK response with optional payload                              */
/* @details Builds packet: [SOF 0xAA | ACK 0x79 | LEN BE | payload | CRC BE]  */
/*          First byte of payload is typically ERR_OK. CRC covers header+payload.*/
/* @param   payload: Pointer to payload data (first byte = error code)        */
/* @param   payloadSize: Payload length in bytes                              */
/* @return  BootloaderStatus_t — OK or TRANSMIT error                         */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t SendAck(uint8_t *payload, Length_t payloadSize){
    BootloaderStatus_t retStatus = BOOTLOADER_NOT_OK;
    responseBuffer[0] = FRAME_START_BYTE; // Start byte
    responseBuffer[1] = FRAME_ACK_BYTE;   // ACK byte
    // length bytes (BE)
    responseBuffer[2] = (payloadSize >> 8) & 0xFF;
    responseBuffer[3] = payloadSize & 0xFF; 

    // Copy payload
    for(Length_t i = 0; i < payloadSize; i++){
        responseBuffer[4 + i] = payload[i];
    }

    // Calculate CRC over SOF+ACK+LEN+payload
    CRC_t responseCRC = CRC_Calculate_Bytes(responseBuffer, HEADER_SIZE + payloadSize);
    responseBuffer[4 + payloadSize]     = (responseCRC >> 24) & 0xFF;
    responseBuffer[4 + payloadSize + 1] = (responseCRC >> 16) & 0xFF;
    responseBuffer[4 + payloadSize + 2] = (responseCRC >> 8)  & 0xFF;
    responseBuffer[4 + payloadSize + 3] = (responseCRC >> 0)  & 0xFF;

    HSERIAL_Status_t hserialStatus = HSERIAL_enuTransmitBuffer(BOOTLOADER_HSERIAL_CHANNEL, responseBuffer, HEADER_SIZE + payloadSize + CRC_SIZE);
    if(hserialStatus != HSERIAL_OK){
        retStatus = BOOTLOADER_ERROR_TRANSMIT;
    }else{
        retStatus = BOOTLOADER_OK;
    }
    return retStatus;
}


/******************************************************************************/
/* @brief Validate CRC32 of received packet                                   */
/* @details Extracts received CRC (last 4B, BE) and compares with calculated  */
/*          CRC over header+payload (HEADER_SIZE + PayloadLength). Uses       */
/*          CRC_Calculate_Bytes() which matches python_gui/protocol.py.       */
/* @param   PayloadLength: DATA length (LEN field)                            */
/* @return  BootloaderStatus_t — BOOTLOADER_OK or CRC_MISMATCH                */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static BootloaderStatus_t CheckCrc(Length_t PayloadLength){
    /* Extract received CRC (BE, last 4 bytes after payload) */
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
/* @details Used before System_Reset() to ensure ACK is transmitted.          */
/* @param   count: Loop iteration count (not time-calibrated)                 */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static void wait_busy(uint32_t count){
    volatile uint32_t i;
    for(i = 0; i < count; i++);
}



