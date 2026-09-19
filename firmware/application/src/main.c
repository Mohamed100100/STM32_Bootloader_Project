/******************************************************************************/
/* @file    main.c                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Application Entry Point — STM32F401CC Demo (LedApp + BL I/F)    */
/* @details Application main() that runs after bootloader jump. Initializes  */
/*          LED demo app and bootloader interface, then enters infinite      */
/*          blink loop. The bootloader interface listens for host's 0xB0      */
/*          command to reset into bootloader.                                 */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#include "APP/LedApp.h"
#include "APP/bootloader_interface.h"

/******************************************************************************/
/* @brief Application main — initialize and run                              */
/* @details                                                                   */
/*          1. initializeLEDApp() — MCU clocks + LED GPIO                     */
/*          2. Bootloader_Interface_init() — HSERIAL UART listener for 0xB0  */
/*          3. runLEDApp() — infinite toggle loop (never returns)             */
/* @param   None                                                              */
/* @return  int — never returns (runLEDApp loops forever)                     */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
int main(void) {
    /* Initialize LED application hardware (MCU + LED) */
    initializeLEDApp();
    
    /* Initialize bootloader interface — listens for Enter Bootloader (0xB0) */
    Bootloader_Interface_init();
    
    /* Run main application loop — blinks LED forever */
    runLEDApp();
    
    return 0;
}
