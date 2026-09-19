/******************************************************************************/
/* @file    LedApp.c                                                         */
/* @author  Eng.Gemy                                                         */
/* @brief   LED Application Implementation — STM32F401CC Demo App            */
/* @details Simple demo: initializes MCU + LED hardware, then toggles the    */
/*          BLACK_PILL_LED forever. Demonstrates successful bootloader jump.  */
/*          Uses busy_wait() for delay (SYSTICK available but unused).        */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#include "LIB/stdtypes.h"
#include "HAL/LED_Driver/led.h"
#include "HAL/MCU_Driver/mcu.h"
#include "MCAL/SYSTICK_TIMER_Driver/systick.h"

#include "APP/LedApp.h"

/******************************************************************************/
/* Private Function Prototypes                                                */
/******************************************************************************/
static void busy_wait(uint32_t duration); /**< @brief Simple busy-wait delay */

/******************************************************************************/
/* @brief Initialize LED application hardware                                 */
/* @details                                                                   */
/*          1. Initializes MCU clocks via MCU_enuInit(&MCU_Configs)           */
/*          2. Initializes LED GPIOs via LED_vdInit() (BLACK_PILL_LED)       */
/*          SYSTICK is available but commented out — busy_wait() is used      */
/*          instead for simplicity.                                            */
/* @param   None                                                              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void initializeLEDApp() {
    /* Initialize MCU clocks (RCC, Flash latency, etc.) */
    volatile MCU_Status_t MCU_status =  MCU_enuInit((MCU_Config_t*)&MCU_Configs);
    (void)MCU_status; // Suppress unused warning — for debugging with volatile

    /* SYSTICK timer — kept commented for minimal demo (busy_wait used instead) */
    // volatile SYSTICK_Status_t SYSTICK_status = SYSTICK_Init(16000000UL, SYSTICK_NO_PRESCALLER);
    // SYSTICK_status = SYSTICK_SetStartValue(1000UL);

    // SYSTICK_StartCount();

    /* Initialize LED hardware (configures GPIO for BLACK_PILL_LED) */
    volatile LED_Status_t LED_status = LED_vdInit();
    (void)LED_status;
}

/******************************************************************************/
/* @brief Run LED application main loop (blocking)                            */
/* @details Toggles BLACK_PILL_LED forever with busy_wait delay. This is the */
/*          visible proof that the bootloader successfully jumped to the app. */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void runLEDApp() {
    while(1){
        /* Toggle on-board LED (e.g., PC13 or PA5 depending on board config) */
        LED_vdToggle(BLACK_PILL_LED);
        // SYSTICK_Wait_ms(1000); // Alternative: precise delay via SYSTICK
        busy_wait(100000); // Simple delay — ~100ms at 16MHz (tuned by trial)
    }
}


/******************************************************************************/
/* @brief Simple busy-wait delay (not time-calibrated)                       */
/* @details Loops `duration` times. Uses volatile counter to prevent          */
/*          compiler optimization. For accurate timing use SYSTICK instead.   */
/* @param   duration: Loop iteration count                                    */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
static void busy_wait(uint32_t duration) {
    for (volatile int i = 0; i < (int)duration; i++);
}
