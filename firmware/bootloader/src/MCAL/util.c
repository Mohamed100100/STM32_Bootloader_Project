/******************************************************************************/
/* @file    util.c                                                           */
/* @author  Eng.Gemy                                                         */
/* @brief   Utility Functions Implementation — Cortex-M Helpers              */
/* @details Implements SetSP() and System_Reset() for bootloader handover.   */
/* @date    2024                                                             */
/* @version 1.0                                                              */
/******************************************************************************/

#include "stm32f4xx.h"      /* CMSIS device header — includes __set_MSP etc. */
#include "MCAL/util.h"


/******************************************************************************/
/* @brief Set Main Stack Pointer (MSP)                                        */
/* @details Wrapper around CMSIS __set_MSP(). Used before jumping to app:    */
/*          SetSP(*(uint32_t*)appBase); // Load app's initial SP             */
/* @param   Address: New MSP value                                            */
/* @return  None                                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void SetSP(int Address)
{
    __set_MSP(Address);
}



/* Define DSB/ISB/disable_irq if not provided by CMSIS headers */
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
/* @brief Trigger system reset via SCB->AIRCR                                */
/* @details Sequence: disable IRQ → DSB → write AIRCR → DSB → infinite loop*/
/*          AIRCR value 0x05FA0004 = VECTKEY (0x05FA) + SYSRESETREQ (bit 2)  */
/* @param   None                                                              */
/* @return  None (never returns)                                              */
/* @author  Eng.Gemy                                                         */
/******************************************************************************/
void System_Reset(void)
{
    __disable_irq();  /* Prevent interrupts during reset sequence */
    __DSB();          /* Ensure all memory accesses complete */
    
    /* Write to SCB->AIRCR (0xE000ED0C) — request system reset */
    *((volatile uint32_t *)0xE000ED0C) = 0x05FA0004;
    
    __DSB();          /* Ensure reset request completes */
    
    while(1);         /* Wait for reset — should never exit */
}
