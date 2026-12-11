#pragma once

#include "driver/gpio.h"

// 来自官方 zhengchen-minicam 板级配置（已验证）
#define AUDIO_I2S_MCLK GPIO_NUM_38
#define AUDIO_I2S_WS   GPIO_NUM_13
#define AUDIO_I2S_BCLK GPIO_NUM_14
#define AUDIO_I2S_DIN  GPIO_NUM_12   // ES8388 ADC -> ESP32
#define AUDIO_I2S_DOUT GPIO_NUM_45   // ESP32 -> ES8388 DAC
#define AUDIO_I2C_SDA  GPIO_NUM_1
#define AUDIO_I2C_SCL  GPIO_NUM_2
#define AUDIO_PA_PIN   GPIO_NUM_NC

#define SAMPLE_RATE 16000

#define LCD_BL_PIN   GPIO_NUM_42
#define LCD_MOSI_PIN GPIO_NUM_41
#define LCD_CLK_PIN  GPIO_NUM_46
#define LCD_DC_PIN   GPIO_NUM_39
#define LCD_CS_PIN   GPIO_NUM_40
#define LCD_RST_PIN  GPIO_NUM_NC
#define LCD_WIDTH    240
#define LCD_HEIGHT   320

#define CAM_D0    GPIO_NUM_7
#define CAM_D1    GPIO_NUM_43
#define CAM_D2    GPIO_NUM_5
#define CAM_D3    GPIO_NUM_6
#define CAM_D4    GPIO_NUM_8
#define CAM_D5    GPIO_NUM_44
#define CAM_D6    GPIO_NUM_10
#define CAM_D7    GPIO_NUM_15
#define CAM_XCLK  GPIO_NUM_17
#define CAM_PCLK  GPIO_NUM_16
#define CAM_VSYNC GPIO_NUM_21
#define CAM_HREF  GPIO_NUM_18

#define BOOT_BUTTON_PIN GPIO_NUM_11
#define STATUS_LED_PIN  GPIO_NUM_48
