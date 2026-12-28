# MicroPython USB DFU 1.1 (DFU mode) interface for the runtime USB device
#
# Install as usb/device/dfu.py, next to usb/device/core.py from micropython-lib.
#
# LLM generated file

from micropython import const, schedule
import os
import struct

from .core import Interface, split_bmRequestType

_CLASS_APP_SPECIFIC = const(0xFE)
_SUBCLASS_DFU = const(0x01)
_PROTOCOL_DFU_MODE = const(0x02)
_DESC_DFU_FUNCTIONAL = const(0x21)

_ATTR_CAN_DNLOAD = const(1 << 0)
_ATTR_CAN_UPLOAD = const(1 << 1)
_ATTR_MANIFEST_TOLERANT = const(1 << 2)

_REQ_TYPE_STANDARD = const(0)
_REQ_TYPE_CLASS = const(1)
_REQ_GET_INTERFACE = const(0x0A)
_REQ_SET_INTERFACE = const(0x0B)
_REQ_DETACH = const(0)
_REQ_DNLOAD = const(1)
_REQ_UPLOAD = const(2)
_REQ_GETSTATUS = const(3)
_REQ_CLRSTATUS = const(4)
_REQ_GETSTATE = const(5)
_REQ_ABORT = const(6)

_STAGE_SETUP = const(1)
_STAGE_DATA = const(2)
_STAGE_ACK = const(3)

_STATE_IDLE = const(2)
_STATE_DNLOAD_SYNC = const(3)
_STATE_DNBUSY = const(4)
_STATE_DNLOAD_IDLE = const(5)
_STATE_MANIFEST_SYNC = const(6)
_STATE_MANIFEST = const(7)
_STATE_UPLOAD_IDLE = const(9)
_STATE_ERROR = const(10)

# bStatus values a handler can report with DFUError
STATUS_OK = const(0x00)
ERR_TARGET = const(0x01)
ERR_FILE = const(0x02)
ERR_WRITE = const(0x03)
ERR_ERASE = const(0x04)
ERR_VERIFY = const(0x07)
ERR_ADDRESS = const(0x08)
ERR_FIRMWARE = const(0x0A)
ERR_VENDOR = const(0x0B)
ERR_UNKNOWN = const(0x0E)
ERR_STALLEDPKT = const(0x0F)


class DFUError(Exception):
    # Raise from a handler to choose the bStatus shown by the host tool
    def __init__(self, status=ERR_VENDOR):
        super().__init__(status)
        self.status = status


class DFUHandler:
    # Override these to decide what DFU data means for your application.
    #
    # begin(), write() and finish() run from the scheduler, outside the USB
    # callback, so they can be slow. read() and abort() run inside the USB
    # callback: keep them short and don't print from them.

    # How long the host should wait for finish(), in ms. Set it (at any time before
    # the download ends) if finish() blocks for long, as USB stops meanwhile.
    finish_ms = 0

    def begin(self):
        # First block of a download is about to be written
        pass

    def write(self, offset, data):
        # data is a memoryview that is only valid during this call
        raise DFUError(ERR_TARGET)

    def finish(self):
        # All data received. Verify and commit; raise DFUError to reject it
        pass

    def read(self, offset, buffer):
        # Fill buffer and return the byte count; a short count ends the upload
        raise DFUError(ERR_TARGET)

    def abort(self):
        # A download was cancelled, failed, or was cut off by a bus reset
        pass


class FileHandler(DFUHandler):
    # Download to a file, replacing it only once complete. Upload reads it back.
    def __init__(self, path, max_size=None):
        self._path = path
        self._part_path = path + ".part"
        self._max_size = max_size
        self._file = None

    def begin(self):
        self._close()
        self._file = open(self._part_path, "wb")

    def write(self, offset, data):
        if self._max_size is not None and offset + len(data) > self._max_size:
            raise DFUError(ERR_ADDRESS)
        if self._file.write(data) != len(data):
            raise DFUError(ERR_WRITE)

    def finish(self):
        self._close()
        try:
            os.remove(self._path)  # FAT can't rename over an existing file
        except OSError:
            pass
        os.rename(self._part_path, self._path)

    def read(self, offset, buffer):
        with open(self._path, "rb") as source:
            source.seek(offset)
            return source.readinto(buffer)

    def abort(self):
        self._close()
        try:
            os.remove(self._part_path)
        except OSError:
            pass

    def _close(self):
        if self._file:
            self._file.close()
            self._file = None


class DFUInterface(Interface):
    # targets is one DFUHandler, or a sequence of (name, DFUHandler) pairs. Each
    # pair becomes an alternate setting, chosen with "dfu-util -a <index or name>".
    #
    # More than one target needs MicroPython 1.29 or later, or the
    # mp_usbd_runtime.c alternate setting patch on older versions.
    def __init__(
        self,
        targets,
        name="MicroPython DFU",
        transfer_size=4096,
        poll_ms=20,
        download=True,
        upload=True,
    ):
        super().__init__()
        if isinstance(targets, DFUHandler):
            targets = ((name, targets),)
        self._targets = targets
        self._alternate = 0
        self._handler = targets[0][1]
        self._poll_ms = poll_ms
        self._attributes = (
            _ATTR_MANIFEST_TOLERANT
            | (_ATTR_CAN_DNLOAD if download else 0)
            | (_ATTR_CAN_UPLOAD if upload else 0)
        )
        self._buffer = memoryview(bytearray(transfer_size))
        self._state = _STATE_IDLE
        self._status = STATUS_OK
        self._offset = 0
        self._length = 0
        self._downloading = False
        self._job = None  # State whose slow work is queued, or None
        self._run_job_ref = self._run_job  # Bind once

    def desc_cfg(self, desc, itf_num, ep_num, strs):
        # DFU only uses the control endpoint, so there are no endpoints here
        for alternate, (name, _) in enumerate(self._targets):
            start = desc.o
            desc.interface(
                itf_num, 0, _CLASS_APP_SPECIFIC, _SUBCLASS_DFU, _PROTOCOL_DFU_MODE, len(strs)
            )
            # Descriptor.interface() always writes bAlternateSetting = 0
            desc.pack_into("B", start + 3, alternate)
            strs.append(name)
        desc.pack(
            "<BBBHHH",
            9,
            _DESC_DFU_FUNCTIONAL,
            self._attributes,
            1000,  # wDetachTimeOut
            len(self._buffer),  # wTransferSize
            0x0110,  # bcdDFUVersion
        )

    def on_reset(self):
        super().on_reset()
        self._to_idle()
        self._select(0)

    def on_interface_control_xfer(self, stage, request):
        request_type, request_code, value, _, length = struct.unpack("<BBHHH", request)
        request_type = split_bmRequestType(request_type)[1]
        if request_type == _REQ_TYPE_STANDARD:
            return self._on_standard(stage, request_code, value)
        if request_type != _REQ_TYPE_CLASS:
            return False

        if stage == _STAGE_SETUP:
            return self._on_setup(request_code, length)
        if stage == _STAGE_DATA and request_code == _REQ_DNLOAD:
            self._length = length
            self._state = _STATE_DNLOAD_SYNC
            self._start_job(_STATE_DNBUSY)
        elif (
            stage == _STAGE_ACK
            and request_code == _REQ_GETSTATUS
            and self._state == _STATE_MANIFEST
            and self._job is None
        ):
            # The host now knows how long to wait, so finish() may block
            self._start_job(_STATE_MANIFEST)
        return True

    def _on_standard(self, stage, request_code, value):
        if request_code == _REQ_SET_INTERFACE and value < len(self._targets):
            if stage == _STAGE_SETUP:
                self._to_idle()  # Cancels with the old handler
                self._select(value)
            return True
        if request_code == _REQ_GET_INTERFACE:
            return bytes((self._alternate,)) if stage == _STAGE_SETUP else True
        return False  # TinyUSB answers the rest

    def _select(self, alternate):
        self._alternate = alternate
        self._handler = self._targets[alternate][1]

    def _on_setup(self, request_code, length):
        state = self._state

        if request_code == _REQ_GETSTATUS:
            return self._get_status()

        if request_code == _REQ_GETSTATE:
            return bytes((state,))

        if request_code == _REQ_DETACH and state == _STATE_IDLE:
            return True  # Sent by "dfu-util -R" before it resets the bus

        if request_code == _REQ_CLRSTATUS and state == _STATE_ERROR:
            self._to_idle()
            return True

        if request_code == _REQ_ABORT and state != _STATE_ERROR:
            self._to_idle()
            return True

        if request_code == _REQ_DNLOAD and self._attributes & _ATTR_CAN_DNLOAD:
            if state == _STATE_DNLOAD_IDLE and length == 0:
                self._state = _STATE_MANIFEST_SYNC
                return True
            if (
                state in (_STATE_IDLE, _STATE_DNLOAD_IDLE)
                and 0 < length <= len(self._buffer)
            ):
                return self._buffer[:length]

        if request_code == _REQ_UPLOAD and self._attributes & _ATTR_CAN_UPLOAD:
            if state in (_STATE_IDLE, _STATE_UPLOAD_IDLE) and length <= len(self._buffer):
                return self._upload(length)

        self._fail(ERR_STALLEDPKT)
        return False

    def _upload(self, length):
        if self._state == _STATE_IDLE:
            self._offset = 0
        try:
            count = self._handler.read(self._offset, self._buffer[:length])
        except Exception as error:
            self._fail(self._status_from(error, ERR_FILE))
            return False
        self._offset += count
        self._state = _STATE_IDLE if count < length else _STATE_UPLOAD_IDLE
        return self._buffer[:count]

    def _get_status(self):
        # The *_SYNC states only exist until the host asks for the status
        if self._state == _STATE_DNLOAD_SYNC:
            self._state = _STATE_DNBUSY if self._job else _STATE_DNLOAD_IDLE
        elif self._state == _STATE_MANIFEST_SYNC:
            self._state = _STATE_MANIFEST

        poll_ms = 0
        if self._state == _STATE_DNBUSY:
            poll_ms = self._poll_ms
        elif self._state == _STATE_MANIFEST:
            poll_ms = max(self._poll_ms, self._handler.finish_ms)
        return struct.pack(
            "<BHBBB", self._status, poll_ms & 0xFFFF, poll_ms >> 16, self._state, 0
        )

    def _start_job(self, job):
        self._job = job
        try:
            schedule(self._run_job_ref, None)
        except RuntimeError:  # Scheduler queue is full
            self._fail(ERR_UNKNOWN)

    def _run_job(self, _):
        job = self._job
        if job is None:
            return  # Cancelled by an abort or a bus reset
        try:
            if job == _STATE_DNBUSY:
                if not self._downloading:
                    self._offset = 0
                    self._downloading = True
                    self._handler.begin()
                self._handler.write(self._offset, self._buffer[: self._length])
            else:
                self._handler.finish()
        except Exception as error:
            if self._job != job:
                return  # Cancelled while the handler was running
            default = ERR_WRITE if job == _STATE_DNBUSY else ERR_FIRMWARE
            self._fail(self._status_from(error, default))
            return

        if self._job != job:
            return  # Cancelled while the handler was running
        self._job = None
        if job == _STATE_DNBUSY:
            self._offset += self._length
            if self._state == _STATE_DNBUSY:
                self._state = _STATE_DNLOAD_IDLE
        else:
            self._downloading = False
            if self._state == _STATE_MANIFEST:
                self._state = _STATE_IDLE

    def _status_from(self, error, default):
        return error.status if isinstance(error, DFUError) else default

    def _cancel(self):
        self._job = None
        if self._downloading:
            self._downloading = False
            self._handler.abort()

    def _fail(self, status):
        self._state = _STATE_ERROR
        self._status = status
        self._cancel()

    def _to_idle(self):
        self._state = _STATE_IDLE
        self._status = STATUS_OK
        self._cancel()
