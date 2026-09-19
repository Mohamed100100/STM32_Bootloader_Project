/******************************************************************************/
/* @file    bootloader.h                                                     */
/* @author  Eng.Gemy                                                         */
/* @brief   Bootloader Public Interface — STM32F401CC UART Bootloader        */
/*          Defines bootloader status codes, application metadata layout,     */
/*          and public APIs for initialization and main loop.                */
/* @details                                                                  */
/*          Memory Layout:                                                    */
/*            Flash 32KB  @ 0x08000000  → Bootloader (Sectors 0-1)            */
/*            APP_META 16KB @ 0x08008000 → AppInfo struct (Sector 2)         */
/*            App 208KB @ 0x0800C000  → Application (Sectors 3-5)            */
/*          The bootloader validates AppInfo at boot (magic, address, size)   */
/*          and jumps to the application if valid and no RAM marker is set.  */
/* @date    2024                                                             */
/* @version 2.1.3                                                            */
/******************************************************************************/

#ifndef BOOTLOADER_H
#define BOOTLOADER_H

#include "LIB/stdtypes.h"

/******************************************************************************/
/* @brief Bootloader status codes                                             */
/* @details Returned by Bootloader_Init() and internal command handlers.      */
/*          Used to report MCU/HSERIAL/CRC/Flash errors to the caller.        */
/******************************************************************************/
typedef enum {
    BOOTLOADER_NOT_OK = 0,          /**< General failure / not initialized   */
    BOOTLOADER_OK,                  /**< Success                             */
    BOOTLOADER_ERROR,               /**< Generic error                       */
    BOOTLOADER_INVALID_COMMAND,     /**< Unknown command code received       */
    BOOTLOADER_TIMEOUT,             /**< Operation timeout                   */
    BOOTLOADER_MCU_INIT_FAILED,     /**< MCU (RCC/clock) init failed         */
    BOOTLOADER_HSERIAL_INIT_FAILED, /**< HSERIAL (UART) init failed          */
    BOOTLOADER_WRONG_LENGTH,        /**< Payload length mismatch             */
    BOOTLOADER_CRC_MISMATCH,        /**< CRC32 mismatch                      */
    BOOTLOADER_ERROR_TRANSMIT,      /**< UART transmit failed                */
    BOOTLOADER_CRC_INIT_FAILED,     /**< CRC peripheral init failed          */
    BOOTLOADER_ERROR_FLASH_LOCKED,  /**< Flash is locked / unlock failed     */
} BootloaderStatus_t;

/******************************************************************************/
/* @brief Application metadata location & magic                               */
/******************************************************************************/
#define APP_INFO_OFFSET             (0x194)           /**< Offset after ISR vector table (404 bytes) — AppInfo starts here inside APP_META */
#define MAGIC_NUMBER                (0xDEADBEEF)      /**< Magic value written by ACTIVATE (0x65) to mark valid application */
#define BOOTLOADERSTART_ADDRESS     (0x08000000)      /**< Base address of Flash (bootloader start) */
#define MAIN_APP_LOCATION_ADDRESS   (BOOTLOADERSTART_ADDRESS + APP_INFO_OFFSET+4) /**< Address of appStartAddress field inside AppInfo */

/******************************************************************************/
/* @brief Application Info structure stored at 0x08008000 (Sector 2)          */
/* @details                                                                   */
/*          Written by the host via CMD_ACTIVATE_APP (0x65):                  */
/*            [size 4B BE | startAddr 4B BE | sectors 1B]                     */
/*          Layout inside Flash:                                              */
/*            reserved[0x194]  — padding to keep AppInfo after vector table   */
/*            magicNumber      — must be 0xDEADBEEF for valid app             */
/*            appStartAddress  — application base (e.g., 0x08008000)          */
/*            appSize          — total application size in bytes              */
/*            usedSectors      — bitmap of sectors (bit 0 = sector 0, etc.)  */
/* @note Validated at boot in main.c before jumping to application.          */
/******************************************************************************/
typedef struct {
    uint8_t  reserved[APP_INFO_OFFSET]; /**< Padding — aligns AppInfo after vector table */
    uint32_t magicNumber;               /**< Magic — 0xDEADBEEF if app is valid */
    uint32_t appStartAddress;           /**< Application start address (Flash) */
    uint32_t appSize;                   /**< Application size in bytes */
    uint8_t  usedSectors;               /**< Bitmap of Flash sectors used by app */
} AppInfo_t;
    
/******************************************************************************/
/* @brief Initialize bootloader hardware                                      */
/* @details Initializes MCU clocks (via MCU_Configs), HSERIAL (UART), and     */
/*          CRC peripheral. Must be called once before Bootloader_Start().    */
/* @param   None                                                              */
/* @return  BootloaderStatus_t — BOOTLOADER_OK on success, error code otherwise*/
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BootloaderStatus_t Bootloader_Init(void);

/******************************************************************************/
/* @brief Start bootloader main loop (blocking, never returns)                */
/* @details Enters infinite loop waiting for UART commands (IRQ-driven).      */
/*          Handles GET_VERSION, ERASE, WRITE, READ, JUMP, ACTIVATE, etc.    */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void Bootloader_Start(void);

#endif /* BOOTLOADER_H */
