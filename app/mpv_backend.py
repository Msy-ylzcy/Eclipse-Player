from __future__ import annotations

import ctypes
import locale
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal


MPV_EVENT_SHUTDOWN = 1
MPV_EVENT_END_FILE = 7
MPV_EVENT_FILE_LOADED = 8
MPV_EVENT_PROPERTY_CHANGE = 22
MPV_FORMAT_NONE = 0
MPV_FORMAT_STRING = 1
MPV_FORMAT_FLAG = 3
MPV_FORMAT_DOUBLE = 5
MPV_FORMAT_INT64 = 4
MPV_FORMAT_NODE = 6
MPV_FORMAT_NODE_ARRAY = 7
MPV_FORMAT_NODE_MAP = 8


class MpvNodeList(ctypes.Structure):
    pass


class MpvNodeValue(ctypes.Union):
    _fields_ = [
        ("string", ctypes.c_char_p),
        ("flag", ctypes.c_int),
        ("int64", ctypes.c_int64),
        ("double", ctypes.c_double),
        ("list", ctypes.POINTER(MpvNodeList)),
        ("byte_array", ctypes.c_void_p),
    ]


class MpvNode(ctypes.Structure):
    _fields_ = [
        ("value", MpvNodeValue),
        ("format", ctypes.c_int),
    ]


MpvNodeList._fields_ = [
    ("num", ctypes.c_int),
    ("values", ctypes.POINTER(MpvNode)),
    ("keys", ctypes.POINTER(ctypes.c_char_p)),
]


class MpvEvent(ctypes.Structure):
    _fields_ = [
        ("event_id", ctypes.c_int),
        ("error", ctypes.c_int),
        ("reply_userdata", ctypes.c_uint64),
        ("data", ctypes.c_void_p),
    ]


class MpvEventProperty(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("format", ctypes.c_int),
        ("data", ctypes.c_void_p),
    ]


class MpvSignals(QObject):
    event = Signal(str, object)
    failed = Signal(str)


class MpvBackend:
    """Small ctypes wrapper; all UI-facing notifications are Qt signals."""

    def __init__(self, library_path: Path, wid: int) -> None:
        self.signals = MpvSignals()
        self._stop = threading.Event()
        self._event_thread: threading.Thread | None = None
        self._handle: int | None = None
        self._load_library(library_path)

        # libmpv expects C-style numeric formatting for options and commands.
        try:
            locale.setlocale(locale.LC_NUMERIC, "C")
        except locale.Error:
            pass

        self._handle = self._lib.mpv_create()
        if not self._handle:
            self._dll_directory.close()
            raise RuntimeError("mpv_create failed")

        try:
            options = {
                "osc": "no",
                "osd-level": "0",
                "input-default-bindings": "no",
                "input-builtin-bindings": "no",
                "input-vo-keyboard": "no",
                "input-cursor": "no",
                "keep-open": "yes",
                "hwdec": "auto-safe",
                "volume-max": "150",
                "af": "lavfi=[alimiter=limit=0.95]",
                "vo": "gpu",
                "gpu-context": "d3d11,angle,win",
                "audio-pitch-correction": "yes",
                "terminal": "no",
            }
            log_path = os.environ.get("ECLIPSE_MPV_LOG_PATH")
            if log_path:
                options["log-file"] = log_path
                options["msg-level"] = "all=warn,autoaspeed=v,af=v"
            for name, value in options.items():
                self._check(
                    self._lib.mpv_set_option_string(
                        self._handle, name.encode(), value.encode()
                    ),
                    f"mpv option {name}",
                )

            # HWND is an unsigned 32-bit value on Windows, represented to mpv as int64.
            hwnd = ctypes.c_int64(ctypes.c_uint32(wid).value)
            self._check(
                self._lib.mpv_set_option(
                    self._handle,
                    b"wid",
                    MPV_FORMAT_INT64,
                    ctypes.byref(hwnd),
                ),
                "mpv wid",
            )

            self._check(self._lib.mpv_initialize(self._handle), "mpv_initialize")
            self._observe(b"time-pos", MPV_FORMAT_DOUBLE)
            self._observe(b"duration", MPV_FORMAT_DOUBLE)
            self._observe(b"pause", MPV_FORMAT_FLAG)
            self._observe(b"volume", MPV_FORMAT_DOUBLE)
            self._observe(b"mute", MPV_FORMAT_FLAG)
            self._observe(b"speed", MPV_FORMAT_DOUBLE)
            self._observe(b"track-list", MPV_FORMAT_NODE)
            self._observe(b"playlist-pos", MPV_FORMAT_INT64)
            self._observe(b"path", MPV_FORMAT_STRING)
            self._event_thread = threading.Thread(
                target=self._event_loop, name="libmpv-events", daemon=True
            )
            self._event_thread.start()
        except BaseException:
            self._lib.mpv_terminate_destroy(self._handle)
            self._handle = None
            self._dll_directory.close()
            raise

    def _load_library(self, library_path: Path) -> None:
        if os.name != "nt":
            raise RuntimeError("This MVP currently targets Windows.")
        if not library_path.is_file():
            raise FileNotFoundError(
                f"libmpv was not found at {library_path}. "
                "Run scripts/get-libmpv.ps1 first."
            )
        # Keep dependent DLL lookup scoped to the vendored runtime directory.
        self._dll_directory = os.add_dll_directory(str(library_path.parent))
        try:
            self._lib = ctypes.CDLL(str(library_path))
        except BaseException:
            self._dll_directory.close()
            raise

        self._lib.mpv_create.argtypes = []
        self._lib.mpv_create.restype = ctypes.c_void_p
        self._lib.mpv_set_option_string.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
        ]
        self._lib.mpv_set_option_string.restype = ctypes.c_int
        self._lib.mpv_set_option.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_void_p,
        ]
        self._lib.mpv_set_option.restype = ctypes.c_int
        self._lib.mpv_initialize.argtypes = [ctypes.c_void_p]
        self._lib.mpv_initialize.restype = ctypes.c_int
        self._lib.mpv_command.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_char_p),
        ]
        self._lib.mpv_command.restype = ctypes.c_int
        self._lib.mpv_observe_property.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_char_p,
            ctypes.c_int,
        ]
        self._lib.mpv_observe_property.restype = ctypes.c_int
        self._lib.mpv_wait_event.argtypes = [ctypes.c_void_p, ctypes.c_double]
        self._lib.mpv_wait_event.restype = ctypes.POINTER(MpvEvent)
        self._lib.mpv_terminate_destroy.argtypes = [ctypes.c_void_p]
        self._lib.mpv_terminate_destroy.restype = None
        self._lib.mpv_error_string.argtypes = [ctypes.c_int]
        self._lib.mpv_error_string.restype = ctypes.c_char_p
        self._lib.mpv_get_property_string.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
        ]
        self._lib.mpv_get_property_string.restype = ctypes.c_void_p
        self._lib.mpv_free.argtypes = [ctypes.c_void_p]
        self._lib.mpv_free.restype = None

    def _check(self, result: int, operation: str) -> None:
        if result < 0:
            message = self._lib.mpv_error_string(result)
            detail = message.decode("utf-8", "replace") if message else str(result)
            raise RuntimeError(f"{operation} failed: {detail}")

    def _observe(self, name: bytes, value_format: int) -> None:
        self._check(
            self._lib.mpv_observe_property(
                self._handle, 0, name, value_format
            ),
            f"observe {name.decode()}",
        )

    def command(self, *args: str) -> None:
        if not self._handle:
            return
        encoded = [arg.encode("utf-8") for arg in args]
        command = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
        self._check(
            self._lib.mpv_command(self._handle, command),
            f"mpv command {args[0] if args else ''}",
        )

    def load(self, path: str) -> None:
        self.command("loadfile", str(Path(path).resolve()), "replace")

    def get_property_string(self, name: str) -> str | None:
        if not self._handle:
            return None
        pointer = self._lib.mpv_get_property_string(self._handle, name.encode())
        if not pointer:
            return None
        try:
            return ctypes.string_at(pointer).decode("utf-8", "replace")
        finally:
            self._lib.mpv_free(pointer)

    def _event_loop(self) -> None:
        while not self._stop.is_set():
            event_ptr = self._lib.mpv_wait_event(self._handle, 0.1)
            if not event_ptr:
                continue
            event = event_ptr.contents
            if event.event_id == MPV_EVENT_SHUTDOWN:
                break
            if event.event_id in (MPV_EVENT_FILE_LOADED, MPV_EVENT_END_FILE):
                self.signals.event.emit(
                    "file-loaded" if event.event_id == MPV_EVENT_FILE_LOADED else "end-file",
                    None,
                )
            elif event.event_id == MPV_EVENT_PROPERTY_CHANGE and event.data:
                prop = ctypes.cast(
                    event.data, ctypes.POINTER(MpvEventProperty)
                ).contents
                name = prop.name.decode("utf-8", "replace") if prop.name else ""
                value = self._property_value(prop)
                if name:
                    self.signals.event.emit(name, value)

    @staticmethod
    def _property_value(prop: MpvEventProperty) -> object:
        if not prop.data:
            return None
        if prop.format == MPV_FORMAT_DOUBLE:
            return ctypes.cast(
                prop.data, ctypes.POINTER(ctypes.c_double)
            ).contents.value
        if prop.format == MPV_FORMAT_FLAG:
            return bool(
                ctypes.cast(prop.data, ctypes.POINTER(ctypes.c_int)).contents.value
            )
        if prop.format == MPV_FORMAT_INT64:
            return ctypes.cast(
                prop.data, ctypes.POINTER(ctypes.c_int64)
            ).contents.value
        if prop.format == MPV_FORMAT_STRING:
            raw = ctypes.cast(
                prop.data, ctypes.POINTER(ctypes.c_char_p)
            ).contents.value
            return raw.decode("utf-8", "replace") if raw else ""
        if prop.format == MPV_FORMAT_NODE:
            return MpvBackend._copy_node(
                ctypes.cast(prop.data, ctypes.POINTER(MpvNode)).contents
            )
        return None

    @staticmethod
    def _copy_node(node: MpvNode, depth: int = 0) -> object:
        if depth > 8:
            return None
        if node.format == MPV_FORMAT_STRING:
            raw = node.value.string
            return raw.decode("utf-8", "replace") if raw else ""
        if node.format == MPV_FORMAT_FLAG:
            return bool(node.value.flag)
        if node.format == MPV_FORMAT_INT64:
            return int(node.value.int64)
        if node.format == MPV_FORMAT_DOUBLE:
            return float(node.value.double)
        if node.format in (MPV_FORMAT_NODE_ARRAY, MPV_FORMAT_NODE_MAP):
            values = node.value.list
            if not values:
                return {} if node.format == MPV_FORMAT_NODE_MAP else []
            entries = values.contents
            if node.format == MPV_FORMAT_NODE_ARRAY:
                return [
                    MpvBackend._copy_node(entries.values[index], depth + 1)
                    for index in range(entries.num)
                ]
            result: dict[str, object] = {}
            for index in range(entries.num):
                key = entries.keys[index]
                name = key.decode("utf-8", "replace") if key else ""
                result[name] = MpvBackend._copy_node(
                    entries.values[index], depth + 1
                )
            return result
        return None

    def close(self) -> None:
        handle = self._handle
        if not handle:
            return
        self._stop.set()
        if self._event_thread and self._event_thread.is_alive():
            self._event_thread.join()
        self._lib.mpv_terminate_destroy(handle)
        self._handle = None
        self._dll_directory.close()
