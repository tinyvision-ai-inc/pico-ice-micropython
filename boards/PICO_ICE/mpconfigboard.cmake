# CMake file for tinyVision.ai boards

if(NOT DEFINED PICO_FLASH_SIZE_BYTES)
    set(PICO_FLASH_SIZE_BYTES 4194304)  # 4MB
endif()
if(NOT DEFINED MICROPY_HW_FLASH_STORAGE_BYTES)
    set(MICROPY_HW_FLASH_STORAGE_BYTES 3145728)  # 4MB - 1MB firmware
endif()

if (PICO_BOARD STREQUAL "pico2_ice")
set(MICROPY_HW_ENABLE_PSRAM 1)
set(MICROPY_HW_PSRAM_CS_PIN 8)
endif()

# The tinyVision.ai boards don't have official pico-sdk support so we define it
# See also: https://github.com/raspberrypi/pico-sdk/tree/master/src/boards/include/boards
list(APPEND PICO_BOARD_HEADER_DIRS ${MICROPY_DIR}/../pico-ice-mpy-module/pico-ice-sdk/include/boards)

# Freeze board.py
set(MICROPY_FROZEN_MANIFEST ${MICROPY_BOARD_DIR}/manifest.py)

set(USER_C_MODULES
    ${PROJECT_DIR}/lib/pico-ice-mpy-module/micropython.cmake
)
