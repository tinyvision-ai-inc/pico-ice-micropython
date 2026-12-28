# Connects a USB CDC port to a machine.UART, following the host's line settings.
# LLM generated file
from machine import UART, Timer

_PARITY = {"N": None, "E": 0, "O": 1}


class UartBridge:
    # Create the CDCInterface with timeout=0, so that it never blocks
    def __init__(self, cdc, uart_id, tx, rx, baudrate=115200, rxbuf=2048, period_ms=2):
        self._cdc = cdc
        self._uart = UART(
            uart_id, baudrate, tx=tx, rx=rx, txbuf=512, rxbuf=rxbuf, timeout=0, timeout_char=0
        )
        self._buffer = memoryview(bytearray(256))
        self._to_uart = b""  # Data that the other side could not take yet
        self._to_host = b""
        self._new_settings = False
        cdc.set_line_coding_cb(self._on_line_coding)
        self._timer = Timer(period=period_ms, mode=Timer.PERIODIC, callback=self._poll)

    def deinit(self):
        self._timer.deinit()
        self._uart.deinit()

    def _on_line_coding(self, _):
        self._new_settings = True  # Runs in a USB callback, so apply it later

    def _poll(self, _):
        if self._new_settings:
            self._new_settings = False
            self._apply_settings()
        self._to_uart = self._move(self._cdc, self._uart, self._to_uart)
        # An empty UART read waits up to 1 ms even with timeout=0
        if self._cdc.is_open() and (self._to_host or self._uart.any()):
            self._to_host = self._move(self._uart, self._cdc, self._to_host, self._uart.any())

    def _move(self, source, sink, pending, limit=256):
        if not pending:
            count = source.readinto(self._buffer[:limit])
            if not count:
                return b""
            pending = self._buffer[:count]
        written = sink.write(pending) or 0
        # Copy what is left, as the buffer is shared by both directions
        return bytes(pending[written:]) if written < len(pending) else b""

    def _apply_settings(self):
        cdc = self._cdc
        try:
            self._uart.init(
                baudrate=cdc.baudrate,
                bits=cdc.data_bits,
                parity=_PARITY[cdc.parity],
                stop=int(cdc.stop_bits),
            )
        except (KeyError, ValueError):
            pass  # The UART can't do this, so keep the previous settings
