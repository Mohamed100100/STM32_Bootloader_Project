/******************************************************************************/
/* @file    LedApp.h                                                         */
/* @author  Eng.Gemy                                                         */
/* @brief   LED Application Public Interface — STM32F401CC Demo App          */
/* @details Provides simple demo application that blinks the on-board LED     */
/*          (BLACK_PILL_LED) using the LED HAL driver. Used to verify that   */
/*          the bootloader correctly jumps to the application.                */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#ifndef LEDAPP_H
#define LEDAPP_H

/******************************************************************************/
/* @brief Initialize LED application hardware                                 */
/* @details Initializes MCU clocks (via MCU_Configs) and LED GPIOs. Must be   */
/*          called once before runLEDApp().                                   */
/* @param   None                                                              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void initializeLEDApp(void);

/******************************************************************************/
/* @brief Run LED application main loop (blocking, never returns)             */
/* @details Toggles BLACK_PILL_LED in an infinite loop with busy-wait delay. */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void runLEDApp(void);


#endif /* LEDAPP_H */
