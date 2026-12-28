import os

ADC0 = None
ADC1 = None
ADC2 = None
ADC3 = None
ADC4 = None
ADC5 = None
ADC6 = None
ADC7 = None
ICE_11 = None
ICE_18 = None
ICE_19 = None
ICE_20 = None
ICE_21 = None
ICE_23 = None
ICE_25 = None
ICE_26 = None
ICE_27 = None
ICE_35 = None
ICE_9 = None
ICE_DONE = None
ICE_RST = None
ICE_SCK = None
ICE_SCL = None
ICE_SDA = None
ICE_SI = None
ICE_SO = None
ICE_SS = None
ICE_CLK = None
LED_B = None
LED_G = None
LED_R = None
PMOD_A1 = None
PMOD_A2 = None
PMOD_A3 = None
PMOD_A4 = None
PMOD_B1 = None
PMOD_B2 = None
PMOD_B3 = None
PMOD_B4 = None

SRAM_SS = None
CLKOUT = None

DEFAULT_BRIDGE_TX = None
DEFAULT_BRIDGE_RX = None

if "pico2-ice" in os.uname().machine:
	LED_G = 0
	LED_R = 1
	ICE_SI = 4
	ICE_SS = 5
	ICE_SCK = 6
	ICE_SO = 7
	LED_B = 9
	ICE_27 = 20
	ICE_35 = 21
	ICE_CLK = 21
	ICE_20 = 22
	ICE_19 = 23
	ICE_26 = 24
	ICE_23 = 25
	ICE_21 = 26
	ICE_18 = 27
	ICE_9 = 28
	ICE_11 = 29
	ICE_25 = 30
	ICE_RST = 31
	PMOD_A3 = 32
	PMOD_A1 = 33
	PMOD_A4 = 34
	PMOD_A2 = 35
	PMOD_B3 = 36
	PMOD_B1 = 37
	PMOD_B4 = 38
	PMOD_B2 = 39
	ICE_DONE = 40
	ADC0 = 40
	ADC1 = 41
	ADC2 = 42
	ADC3 = 43
	ADC4 = 44
	ADC5 = 45
	ADC6 = 46
	ADC7 = 47
	ICE_SDA = 2
	ICE_SCL = 3
	DEFAULT_BRIDGE_TX = ICE_9
	DEFAULT_BRIDGE_RX = ICE_11
elif "pico-ice" in os.uname().machine:
	ICE_27 = 0
	ICE_25 = 1
	ICE_21 = 2
	ICE_19 = 3
	ICE_26 = 4
	ICE_23 = 5
	ICE_20 = 6
	ICE_18 = 7
	ICE_SI = 8
	ICE_SS = 9
	ICE_SCK = 10
	ICE_SO = 11
	LED_G = 12
	LED_R = 13
	SRAM_SS = 14
	LED_B = 15
	PMOD_A3 = 16
	PMOD_A1 = 17
	PMOD_A4 = 18
	PMOD_A2 = 19
	PMOD_B3 = 20
	PMOD_B1 = 21
	PMOD_B4 = 22
	PMOD_B2 = 23
	ICE_35 = 24
	CLKOUT = 25
	ADC0 = 26
	ICE_DONE = 26
	ADC1 = 27
	ADC2 = 28
	ADC3 = 29
	ICE_RST = 27
	ICE_CLK = 24
	DEFAULT_BRIDGE_TX = ICE_27
	DEFAULT_BRIDGE_RX = ICE_25

_DEFAULT_MAIN = """\
import ice
import ice_dfu
import usb.device
from machine import Pin
from uart_bridge import UartBridge
from usb.device.cdc import CDCInterface

CDONE = Pin(ICE_DONE, Pin.IN)

# Initialize FPGA instance from the board's pins
FPGA = ice.fpga(
	cdone=CDONE,
	clock=Pin(ICE_CLK),
	creset=Pin(ICE_RST),
	cram_cs=Pin(ICE_SS),
	cram_mosi=Pin(ICE_SI),
	cram_sck=Pin(ICE_SCK),
	frequency=48
)

# Then the FPGA's flash chip in the same way
FLASH = ice.flash(
	miso=Pin(ICE_SI),
	mosi=Pin(ICE_SO),
	sck=Pin(ICE_SCK),
	cs=Pin(ICE_SS)
)

BRIDGE_TX = Pin(DEFAULT_BRIDGE_TX)
BRIDGE_RX = Pin(DEFAULT_BRIDGE_RX)

# Create a CDC bridge interface
cdc_bridge_port = CDCInterface(timeout=0)
bridge = UartBridge(cdc_bridge_port, 0, tx=BRIDGE_TX, rx=BRIDGE_RX)

# Initialize micropython-side USB
# So these classes come after the built-in classes, in that order:
# 1. Micropython CDC ACM console
# 2. Micropython MSC access to the filesystem
# 3. The iCE40 DFU interface
# 4. The CDC ACM bridge configured here: cdc_bridge_port
# You can add more classes yourself by modifying this main.py file
usb.device.get().init(
	ice_dfu.interface(FPGA, FLASH, CDONE),
	cdc_bridge_port,
	# Add new classes here
	builtin_driver=True, # Keep Micropython Console and MSC
	device_class=0xEF, # Composite device EF/02/01: "This device uses Interface Association Descriptors"
	device_subclass=0x02,
	device_protocol=0x01,
)

# Start FPGA if there was a bitstream in flash
FPGA.start()
"""

# Write default main.py so users can change it, it is then ran immediately after this
try:
    os.stat("/main.py")
except OSError:
    with open("/main.py", "w") as main_file:
        main_file.write(_DEFAULT_MAIN)

del os
