from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.json_store import JsonStateStore


def wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="eclipse-json-test-") as temporary:
        path = Path(temporary) / "playback.json"
        store = JsonStateStore(path)
        store._write({"version": 1, "playlist": ["baseline.mkv"]})

        entered = threading.Event()
        release = threading.Event()
        original_write = store._write

        def delayed_write(value: dict) -> None:
            entered.set()
            if not release.wait(2):
                raise TimeoutError("Timed out waiting to test the captured JSON snapshot.")
            original_write(value)

        store._write = delayed_write
        mutable = {"version": 1, "playlist": ["first.mkv"]}
        store.save_async(mutable)
        if not entered.wait(2):
            raise RuntimeError("Background JSON writer did not start.")
        mutable["playlist"].append("mutated-after-submit.mkv")
        release.set()
        if not wait_for(lambda: path.exists() and "first.mkv" in path.read_text(encoding="utf-8")):
            raise RuntimeError("Async JSON write did not complete.")
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["playlist"] != ["first.mkv"]:
            raise RuntimeError(f"Nested state was not snapshotted: {saved}")

        old_state = saved
        with patch("app.json_store.os.replace", side_effect=OSError("simulated replace failure")):
            try:
                store._write({"version": 1, "playlist": ["new.mkv"]})
            except OSError:
                pass
            else:
                raise RuntimeError("Atomic replace fault injection did not trigger.")
        if json.loads(path.read_text(encoding="utf-8")) != old_state:
            raise RuntimeError("Failed atomic replace damaged the previous JSON file.")
        leftovers = list(Path(temporary).glob(".playback-*.tmp"))
        if leftovers:
            raise RuntimeError(f"Temporary JSON files were not cleaned: {leftovers}")

        store._write = original_write
        store.save_async({"version": 1, "playlist": ["fast-close.mkv"]})
        store.close()
        if not wait_for(
            lambda: json.loads(path.read_text(encoding="utf-8")).get("playlist")
            == ["fast-close.mkv"]
        ):
            raise RuntimeError("Fast asynchronous close did not finish a complete JSON write.")
        print("JSON store test: PASS")
        print("Nested snapshot, replace-failure recovery, temp cleanup, and fast close verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
