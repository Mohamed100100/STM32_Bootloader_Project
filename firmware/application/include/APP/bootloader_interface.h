/******************************************************************************/
/* @file    bootloader_interface.h                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Bootloader Interface (App Side) — Enter Bootloader Command (0xB0)*/
/* @details Provides the application-side handler for the host's              */
/*          "Enter Bootloader Mode" command. When the host sends 0xB0 via    */
/*          UART, this module writes a marker to RAM and resets into the     */
/*          bootloader — no BOOT0 button needed.                              */
/*                                                                            */
/*          Protocol (App side, minimal):                                     */
/*            RX: [0xAA | 0xB0 | 0x0000 | CRC]  (no payload)                  */
/*            TX: [0xAA | 0x79 | 0x0001 | 0x00 | CRC]  (ACK, ERR_OK)           */
/*          After ACK: write 0x11223344 to 0x2000FFFC, busy-wait, then       */
/*          System_Reset() — bootloader detects marker and stays active.      */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#ifndef BOOTLOADER_INTERFACE_H
#define BOOTLOADER_INTERFACE_H

/******************************************************************************/
/* @brief Bootloader Interface status codes                                   */
/* @details Mirrors bootloader.h but for the app-side interface module.       */
/******************************************************************************/
typedef enum {
    BOOTLOADER_NOT_OK,           /**< General failure */
    BOOTLOADER_OK,               /**< Success */
    BOOTLOADER_HSERIAL_INIT_FAILED, /**< HSERIAL init failed */
    BOOTLOADER_ERROR,            /**< Generic error */
    BOOTLOADER_ERROR_TRANSMIT,   /**< UART transmit failed */
    BOOTLOADER_INVALID_COMMAND,  /**< Unknown command */
    BOOTLOADER_WRONG_LENGTH,     /**< Payload length mismatch */
    BOOTLOADER_CRC_MISMATCH,     /**< CRC error */
} BLIF_Status_t;

/******************************************************************************/
/* @brief Initialize bootloader interface (app side)                          */
/* @details Initializes HSERIAL (UART) and arms async RX for header. Must be  */
/*          called once from app's main() after MCU/LED init.                */
/* @param   None                                                              */
/* @return  BLIF_Status_t — BOOTLOADER_OK or HSERIAL error                    */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
BLIF_Status_t Bootloader_Interface_init(void);


#endif /* BOOTLOADER_INTERFACE_H */
