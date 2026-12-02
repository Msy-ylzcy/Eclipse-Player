from __future__ import annotations

import copy
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Signal


class JsonStateStore(QObject):
    loaded = Signal(dict)
    failed = Signal(str)

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="player-state"
        )
        self._closed = False

    def load_async(self) -> None:
        future = self._executor.submit(self._read)

        def finish(result) -> None:
            if self._closed:
                return
            try:
                self.loaded.emit(result.result())
            except Exception as exc:
                self.failed.emit(f"读取播放记录失败：{exc}")

        future.add_done_callback(finish)

    def save_async(self, state: dict) -> None:
        if self._closed:
            return
        snapshot = copy.deepcopy(state)
        future = self._executor.submit(self._write, snapshot)

        def report_error(result) -> None:
            if self._closed:
                return
            try:
                result.result()
            except Exception as exc:
                self.failed.emit(f"保存播放记录失败：{exc}")

        future.add_done_callback(report_error)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=False)

    def _read(self) -> dict:
        if not self._path.exists():
            return {}
        with self._path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
        if not isinstance(value, dict) or value.get("version") != 1:
            return {}
        return value

    def _write(self, state: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=".playback-",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temp_path = Path(stream.name)
                json.dump(state, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, self._path)
        finally:
            if temp_path and temp_path.exists():
                temp_path.unlink()
