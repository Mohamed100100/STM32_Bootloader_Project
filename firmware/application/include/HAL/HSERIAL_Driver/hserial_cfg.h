/******************************************************************************/
/* @file    hserial_cfg.h                                                      */
/* @author  Eng.Gemy                                                         */
/* @brief   Auto-commented — author standardized to Eng.Gemy                 */
/******************************************************************************/

#ifndef HSERIAL_CFG_H
#define HSERIAL_CFG_H


typedef enum {
    HSERIAL_CHANNEL_1 = 0,
    BOOTLOADER_HSERIAL_CHANNEL = 1,
    // HSERIAL_CHANNEL_2,
    // HSERIAL_SENSOR_TEMP,

    HSERIAL_CHANNEL_LENGTH
} HSERIAL_Channel_t;



#endif // HSERIAL_CFG_H