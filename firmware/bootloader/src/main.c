/******************************************************************************/
/* @file    main.c                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Bootloader Entry Point — STM32F401CC                             */
/* @details Implements the power-on boot decision for the custom bootloader:  */
/*                                                                            */
/*          1. Reads AppInfo from APP_META (@ 0x08008000, __app_meta_start)  */
/*          2. Validates: magic == 0xDEADBEEF, address self-consistent,      */
/*             size > 0, and RAM marker != BOOTLOADER_MARKER_VALUE            */
/*          3. If valid → sets MSP to app's initial stack pointer and jumps   */
/*             to the application's reset handler (appBase + 4)               */
/*          4. Otherwise → clears RAM marker and enters bootloader loop       */
/*                                                                            */
/*          RAM Marker Protocol (with application):                           */
/*            App writes 0x11223344 to 0x2000FFFC (last 4B of 64KB RAM) then  */
/*            calls System_Reset(). Bootloader detects marker and stays       */
/*            active instead of jumping, then clears it.                      */
/*                                                                            */
/*          Linker: __app_meta_start comes from CustomLinkerScript.ld         */
/*                  (APP_META @ 0x08008000, 16KB, Sector 2)                  */
/* @date    2024                                                             */
/* @version 2.1.3                                                            */
/******************************************************************************/

#include "APP/bootloader.h"
#include "MCAL/util.h"

/* -------------------------------------------------------------------------- */
/* RAM marker — last 4 bytes of 64KB SRAM (0x20000000 + 64KB - 4 = 0x2000FFFC)*/
/* Used for App → Bootloader handover without BOOT0 button.                  */
/* -------------------------------------------------------------------------- */
#define BOOTLOADER_MARKER_ADDRESS   (0x2000FFFC)  /**< RAM address for boot marker */
#define BOOTLOADER_MARKER_VALUE     (0x11223344)  /**< Value meaning "stay in bootloader" */
#define BOOTLOADER_MARKER_PTR       (*(volatile uint32_t *)BOOTLOADER_MARKER_ADDRESS) /**< Volatile pointer to marker */

/* Linker symbol — start of APP_META section (0x08008000) */
extern uint32_t __app_meta_start;

/* Cached address of __app_meta_start for boot decision (set at startup) */
uint32_t addr = (uint32_t)&__app_meta_start;

/******************************************************************************/
/* @brief  Main — bootloader boot decision and handover                      */
/* @details                                                                   */
/*          Flow:                                                             */
/*            AppInfo* appInfo = *(AppInfo**)&__app_meta_start;              */
/*            if (valid && marker != 0x11223344) → jump to app               */
/*            else → clear marker → Bootloader_Init() → Bootloader_Start()   */
/*                                                                            */
/*          Jump sequence (Cortex-M4):                                        */
/*            AppEntryPoint = *(uint32_t*)(appStartAddress + 4); // Reset Handler*/
/*            SetSP(*(uint32_t*)appStartAddress); // MSP = app's initial SP */
/*            AppEntryPoint();                    // Branch to app            */
/* @param   None                                                              */
/* @return  int — never returns on success (jumps or loops forever)           */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
int main(void)
{
    /* Base address of APP_META (where AppInfo is stored) */
    uint32_t AppAddress = addr; // Typically 0x08008000

    /* AppInfo pointer — stored as first word at APP_META (written by ACTIVATE) */
    AppInfo_t* appInfo = (AppInfo_t*)(*(uint32_t *)AppAddress);

    /* RAM marker pointer */
    uint32_t * markerAdderress = (uint32_t *)BOOTLOADER_MARKER_ADDRESS;

    /* ---------------------------------------------------------------------- */
    /* Boot decision: jump to application if all conditions pass              */
    /*   - magicNumber == 0xDEADBEEF (app marked valid by ACTIVATE 0x65)    */
    /*   - appStartAddress is self-consistent (points to AppInfo itself)     */
    /*   - appSize > 0                                                        */
    /*   - RAM marker != 0x11223344 (not requested to stay in BL)            */
    /* ---------------------------------------------------------------------- */
    if ((appInfo->magicNumber == MAGIC_NUMBER)&&(appInfo->appStartAddress == (uint32_t)appInfo) && (appInfo->appSize > 0)&&(*markerAdderress != BOOTLOADER_MARKER_VALUE))
    {
        /** @brief Function pointer to application reset handler */
        void (*AppEntryPoint)(void);

        /* Reset handler is at appBase + 4 (second word of vector table) */
        AppEntryPoint = (void (*)(void))(*(uint32_t *)(appInfo->appStartAddress+4));

        /* Set Main Stack Pointer to app's initial SP (first word of vector table) */
        SetSP(*(uint32_t *)(appInfo->appStartAddress));

        /* Jump to application — never returns */
        AppEntryPoint();
    }

    /* Clear RAM marker so next reset boots normally (unless app sets it again) */
    *markerAdderress = 0;
    
    /* Initialize bootloader hardware (MCU clocks, HSERIAL/UART, CRC) */
    BootloaderStatus_t status = Bootloader_Init();
    
    if (status == BOOTLOADER_OK)
    {
        /* Enter infinite command loop (IRQ-driven UART) — never returns */
        Bootloader_Start();
    }
    else
    {
        /* Init failed — halt (could add LED error indication here) */
        while (1) {}
    }
    
    return 0;
}
