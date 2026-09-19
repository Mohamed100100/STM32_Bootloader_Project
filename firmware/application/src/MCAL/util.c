/******************************************************************************/
/* @file    util.c                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Utility Functions Implementation — Cortex-M Helpers (App)        */
/* @details Implements SetSP() and System_Reset() for app → bootloader       */
/*          handover (0xB0 command).                                          */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#include "stm32f4xx.h"      /* CMSIS device header */
#include "MCAL/util.h"


/******************************************************************************/
/* @brief Set Main Stack Pointer (MSP)                                        */
/* @param   Address: New MSP value                                            */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void SetSP(int Address)
{
    __set_MSP(Address);
}



/* Define DSB/ISB/disable_irq if not provided by CMSIS */
#ifndef __DSB
    #define __DSB()  __asm volatile ("dsb 0xF" ::: "memory") /**< Data Sync Barrier */
#endif

#ifndef __ISB
    #define __ISB()  __asm volatile ("isb 0xF" ::: "memory") /**< Instruction Sync Barrier */
#endif

#ifndef __disable_irq
    #define __disable_irq()  __asm volatile ("cpsid i" ::: "memory") /**< Disable interrupts */
#endif

/******************************************************************************/
/* @brief Trigger system reset via SCB->AIRCR (0xE000ED0C = 0x05FA0004)      */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void System_Reset(void)
{
    __disable_irq();
    __DSB();
    
    *((volatile uint32_t *)0xE000ED0C) = 0x05FA0004; /* SYSRESETREQ */
    
    __DSB();
    
    while(1);
}
