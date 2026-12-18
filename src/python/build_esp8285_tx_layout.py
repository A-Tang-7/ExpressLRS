import json
from pathlib import Path

Import("env")

## @brief ESP8285 默认 UART0 和 HSPI 的固定引脚，值为 GPIO 编号。
FIXED_PINS = {
    "serial_rx": 3,
    "serial_tx": 1,
    "radio_miso": 12,
    "radio_mosi": 13,
    "radio_sck": 14,
}

## @brief 将 V3 硬件布局中的引脚映射到 V2 的目标宏。
PIN_MACROS = {
    "serial_rx": "GPIO_PIN_RCSIGNAL_RX",
    "serial_tx": "GPIO_PIN_RCSIGNAL_TX",
    "radio_miso": "GPIO_PIN_MISO",
    "radio_mosi": "GPIO_PIN_MOSI",
    "radio_sck": "GPIO_PIN_SCK",
    "radio_busy": "GPIO_PIN_BUSY",
    "radio_dio1": "GPIO_PIN_DIO1",
    "radio_nss": "GPIO_PIN_NSS",
    "radio_rst": "GPIO_PIN_RST",
    "power_enable": "GPIO_PIN_PA_ENABLE",
    "power_rxen": "GPIO_PIN_RX_ENABLE",
    "power_txen": "GPIO_PIN_TX_ENABLE",
    "button": "GPIO_PIN_BUTTON",
    "led_red": "GPIO_PIN_LED_RED",
    "led_green": "GPIO_PIN_LED_GREEN",
    "led_blue": "GPIO_PIN_LED_BLUE",
    "misc_fan_en": "GPIO_PIN_FAN_EN",
}

## @brief V3 功率档位的序号与 V2 PowerLevels_e 一致，范围为 0 到 7。
POWER_LEVELS = (
    "PWR_10mW", "PWR_25mW", "PWR_50mW", "PWR_100mW",
    "PWR_250mW", "PWR_500mW", "PWR_1000mW", "PWR_2000mW",
)


## @brief 将单 SX1280 布局转换成 V2 编译期定义。
## @param layout 从 V3 硬件 JSON 读取的对象。
## @return 编译时自动包含的 C/C++ 头文件内容。
## @exception ValueError 串口、射频引脚或校准表与目标不兼容。
def render_header(layout):
    # 检查目标的射频芯片数量和功率控制方式。
    if not isinstance(layout, dict):
        raise ValueError("Expected a hardware JSON object")
    if layout.get("radio_nss_2", -1) != -1 or layout.get("power_control", 0) != 0:
        raise ValueError("Expected one SX1280 with radio-controlled output power")

    # 单色 LED 在 V3 布局中可以使用 led，映射到 V2 TX 的状态灯。
    layout = dict(layout)
    layout.setdefault("led_red", layout.get("led", -1))
    defines = []
    used_pins = {}
    for field, macro in PIN_MACROS.items():
        pin = layout.get(field, FIXED_PINS.get(field, -1))
        if type(pin) is not int or not -1 <= pin <= 16 or pin in (6, 7, 8, 11):
            raise ValueError(f"{field} is not a usable ESP8285 GPIO")
        if field in FIXED_PINS and pin != FIXED_PINS[field]:
            raise ValueError(f"{field} must be GPIO{FIXED_PINS[field]} on ESP8285")
        # GPIO16 无法接收 DIO1 上升沿中断，NSS 也必须有实际的片选引脚。
        if field == "radio_dio1" and pin in (-1, 16):
            raise ValueError("radio_dio1 requires an interrupt-capable GPIO")
        if field == "radio_nss" and pin == -1:
            raise ValueError("radio_nss is required")
        if pin == -1:
            continue
        if pin in used_pins:
            raise ValueError(f"{field} and {used_pins[pin]} both use GPIO{pin}")
        used_pins[pin] = field
        defines.append(f"#define {macro} {pin}")

    # 射频 DC/DC 与 LED 极性使用 V3 布局中的布尔值，默认使用 LDO 和高有效 LED。
    for color in ("red", "green", "blue"):
        inverted = layout.get(f"led_{color}_invert", False)
        if type(inverted) is not bool:
            raise ValueError(f"led_{color}_invert must be true or false")
        defines.append(f"#define GPIO_LED_{color.upper()}_INVERTED {int(inverted)}")
    use_dcdc = layout.get("radio_dcdc", False)
    if type(use_dcdc) is not bool:
        raise ValueError("radio_dcdc must be true or false")
    if use_dcdc:
        defines.append("#define USE_SX1280_DCDC 1")

    # 功率表从最小档开始连续排列，各元素是 SX1280 的输出设定值（dBm）。
    minimum = layout.get("power_min")
    maximum = layout.get("power_max")
    limited = layout.get("power_high", maximum)
    default = layout.get("power_default", minimum)
    if any(type(level) is not int for level in (minimum, maximum, limited, default)):
        raise ValueError("Power levels must be integer indices from 0 to 7")
    if not 0 <= minimum <= limited <= maximum < len(POWER_LEVELS) or not minimum <= default <= maximum:
        raise ValueError("Invalid minimum, maximum, high or default power level")
    values = layout.get("power_values")
    if (not isinstance(values, list) or len(values) != maximum - minimum + 1
            or any(type(value) is not int or not -18 <= value <= 13 for value in values)):
        raise ValueError("Expected one radio power value (-18 to 13 dBm) per power level")
    for macro, level in (("MinPower", minimum), ("MaxPower", maximum),
                         ("HighPower", limited), ("DefaultPower", default)):
        defines.append(f"#define {macro} {POWER_LEVELS[level]}")
    defines.append("#define POWER_OUTPUT_VALUES {" + ", ".join(map(str, values)) + "}")

    # UART0 的发送引脚用于 CRSF，关闭会占用同一硬件串口的调试输出。
    return "\n".join([
        "#pragma once",
        "/** @brief ESP8285 TX 的目标标识和串口资源分配。 */",
        "#ifndef DEVICE_NAME",
        '#define DEVICE_NAME "ELRS 8285 TX"',
        "#endif",
        "#define Regulatory_Domain_ISM_2400 1",
        "#define GPIO_PIN_DEBUG_RX (-1)",
        "#define GPIO_PIN_DEBUG_TX (-1)",
        "/** @brief 按 V3 硬件布局生成的引脚、极性和功率校准值。 */",
        *defines,
        "",
    ])


# 在编译目录生成头文件，让修改 JSON 后的下一次 Build 自动应用配置。
hardware_path = Path(env.subst("$PROJECT_DIR")) / env.GetProjectOption("custom_hardware_config")
header_path = Path(env.subst("$BUILD_DIR")) / "unified_esp8285_tx_hardware.h"
try:
    header = render_header(json.loads(hardware_path.read_text(encoding="utf-8-sig")))
    header_path.parent.mkdir(parents=True, exist_ok=True)
    if not header_path.exists() or header_path.read_text(encoding="utf-8") != header:
        header_path.write_text(header, encoding="utf-8")
except (OSError, ValueError) as exc:
    raise RuntimeError(f"Invalid ESP8285 TX hardware config {hardware_path}: {exc}") from exc
env.Append(CPPPATH=[str(header_path.parent)])
