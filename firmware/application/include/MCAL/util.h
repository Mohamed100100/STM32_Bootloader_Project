/******************************************************************************/
/* @file    util.h                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Utility Functions Interface — Cortex-M Helpers (Application)     */
/* @details Same as bootloader util.h — MSP setup and system reset helpers. */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#ifndef UTIL_H
#define UTIL_H

/******************************************************************************/
/* @brief Set Main Stack Pointer (MSP)                                        */
/* @param   Address: New MSP value                                            */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void SetSP(int Address);

/******************************************************************************/
/* @brief Trigger system reset via SCB->AIRCR                                */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void System_Reset(void);

#endif /* UTIL_H */
