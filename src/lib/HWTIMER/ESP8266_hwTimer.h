#pragma once

#include <stdio.h>
#include "targets.h"

#define TimerIntervalUSDefault 20000

extern "C"
{
#include "user_interface.h"
}

class hwTimer
{
public:
	static volatile uint32_t HWtimerInterval;
	static volatile bool isTick;
	static volatile int32_t PhaseShift;
	static volatile int32_t FreqOffset;
	static bool running;
	static uint32_t NextTimeout;

	static void init();
	static void stop();
	static void resume();
	static void callback();
	static void updateInterval(uint32_t newTimerInterval);
	static void resetFreqOffset();
	static void incFreqOffset();
	static void decFreqOffset();
	static void phaseShift(int32_t newPhaseShift);

	/** @brief  由 Timer0 中断调用的默认空回调，常驻 IRAM。 */
	static void nullCallback(void);
	static void (*callbackTick)();
	static void (*callbackTock)();
};
