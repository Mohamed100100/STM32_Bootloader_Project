/******************************************************************************/
/* @file    util.h                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Utility Functions Interface — Cortex-M Helpers                   */
/* @details Provides low-level helpers used by bootloader: MSP setup and     */
/*          system reset via SCB->AIRCR.                                      */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#ifndef UTIL_H
#define UTIL_H

/******************************************************************************/
/* @brief Set Main Stack Pointer (MSP)                                        */
/* @details Writes the given address to the Cortex-M MSP register via        */
/*          __set_MSP(). Used before jumping to application.                  */
/* @param   Address: New MSP value (typically app's initial SP)              */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void SetSP(int Address);

/******************************************************************************/
/* @brief Trigger system reset (reset into bootloader or app)                 */
/* @details Writes 0x05FA0004 to SCB->AIRCR (SYSRESETREQ) after disabling   */
/*          interrupts and DSB barriers. Never returns.                       */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void System_Reset(void);

#endif /* UTIL_H */
