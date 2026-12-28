# DFU for the pico-ice boards, matching the pico-ice-sdk layout:
#   dfu-util -d 1209:b1c0 -a 0 -D bitstream.bin    external flash
#   dfu-util -d 1209:b1c0 -a 1 -D bitstream.bin    CRAM
#
# The bitstream is collected in RAM (no PSRAM needed), then passed to the
# stock fpga.cram(file) or flash.write(file).
# LLM generated file

from usb.device.dfu import DFUError, DFUHandler, DFUInterface, ERR_ADDRESS, ERR_FIRMWARE

_PAGE_SIZE = 256
_SECTOR_SIZE = 4096
_SECTOR_MS = 70  # Typical time to erase and program one flash sector


class BitstreamFile:
    # What fpga.cram() and flash.write() need from a file. read() returns the
    # buffer itself, as io.BytesIO.read() would need a second copy.
    def __init__(self, max_size):
        self._data = bytearray(max_size)
        self._length = 0

    def write(self, data):
        end = self._length + len(data)
        self._data[self._length : end] = data
        self._length = end

    def tell(self):
        return self._length

    def seek(self, offset):
        pass

    def read(self):
        return memoryview(self._data)[: self._length]


class BufferHandler(DFUHandler):
    def __init__(self, max_size):
        self._max_size = max_size
        self._file = None

    def begin(self):
        self._file = BitstreamFile(self._max_size)

    def write(self, offset, data):
        if offset + len(data) > self._max_size:
            raise DFUError(ERR_ADDRESS)
        self._file.write(data)

    def finish(self):
        try:
            self.load(self._file)
        finally:
            self._file = None

    def abort(self):
        self._file = None

    def load(self, file):
        raise NotImplementedError


class CramHandler(BufferHandler):
    def __init__(self, fpga, cdone, max_size):
        super().__init__(max_size)
        self._fpga = fpga
        self._cdone = cdone

    def load(self, file):
        self._fpga.stop()  # cram() needs CRESET to be driven already
        self._fpga.cram(file)
        if not self._cdone.value():
            raise DFUError(ERR_FIRMWARE)  # Bitstream rejected


class FlashHandler(BufferHandler):
    def __init__(self, fpga, flash, max_size):
        super().__init__(max_size)
        self._fpga = fpga
        self._flash = flash

    def write(self, offset, data):
        super().write(offset, data)
        self.finish_ms = ((offset + len(data)) // _SECTOR_SIZE + 1) * _SECTOR_MS

    def load(self, file):
        # flash.write() always programs whole pages
        file.write(b"\xff" * (-file.tell() % _PAGE_SIZE))
        self._fpga.stop()  # Keep the FPGA off the shared SPI bus
        self._flash.write(file)
        self._fpga.start()  # Boot the new bitstream


# max_size must be a multiple of the 256 byte page. It is allocated for each
# download, and the default fits every iCE40 (HX8K: 135100 bytes) on an RP2040.
def interface(fpga, flash, cdone, max_size=105 * 1024):
    return DFUInterface(
        (
            ("iCE40 DFU (Flash)", FlashHandler(fpga, flash, max_size)),
            ("iCE40 DFU (CRAM)", CramHandler(fpga, cdone, max_size)),
        ),
        upload=False,
    )
