from __future__ import annotations

import json
import os
import sys
import tempfile
import wave
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main_window import MainWindow


def main() -> int:
    temp_dir = tempfile.TemporaryDirectory(prefix="eclipse-ui-smoke-")
    root = Path(temp_dir.name)
    state_path = root / "playback.json"
    subtitle_path = root / "smoke.srt"
    media_path = root / "resume-smoke.wav"
    with wave.open(str(media_path), "wb") as media:
        media.setnchannels(1)
        media.setsampwidth(2)
        media.setframerate(44100)
        media.writeframes(b"\0\0" * 44100 * 4)
    subtitle_path.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nSmoke subtitle\n",
        encoding="utf-8",
    )
    previous_state_path = os.environ.get("ECLIPSE_PLAYER_STATE_PATH")
    os.environ["ECLIPSE_PLAYER_STATE_PATH"] = str(state_path)

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow([])
    window.resize(760, 500)
    window.show()
    failures: list[Exception] = []
    state_deadline = 0
    restored_window: MainWindow | None = None

    def start_playback() -> None:
        try:
            if not window._backend:
                raise RuntimeError("libmpv did not initialize.")
            backend = window._backend
            backend.command(
                "loadfile",
                "av://lavfi:testsrc=duration=20:size=320x240:rate=30",
                "replace",
            )
            backend.command(
                "audio-add",
                "av://lavfi:sine=frequency=440:duration=20",
                "select",
                "English",
                "en",
            )
            backend.command(
                "audio-add",
                "av://lavfi:sine=frequency=660:duration=20",
                "select",
                "Commentary",
                "en",
            )
            backend.command("sub-add", str(subtitle_path), "select")
            QTimer.singleShot(650, check_tracks)
        except Exception as exc:
            fail(exc)

    def check_tracks() -> None:
        try:
            if len(window._audio_tracks) != 2 or len(window._subtitle_tracks) != 1:
                raise RuntimeError(
                    "Track-list decoding failed: "
                    f"audio={window._audio_tracks}, subs={window._subtitle_tracks}"
                )
            window._set_speed(0.75)
            window._mark_preferences_touched()
            window._on_state_loaded(
                {
                    "version": 1,
                    "speed": 2.0,
                    "volume": 25,
                    "playlist": [],
                }
            )
            if abs(window._speed - 0.75) > 0.05 or window.volume_slider.value() != 100:
                raise RuntimeError("Late playback-state loading overwrote user preferences.")
            window._rebuild_audio_menu()
            window._rebuild_subtitle_menu()
            if len(window.audio_menu.actions()) != 2:
                raise RuntimeError("Audio track menu did not expose both tracks.")
            subtitle_labels = [action.text() for action in window.subtitle_menu.actions()]
            if not any("smoke.srt" in label for label in subtitle_labels):
                raise RuntimeError(f"Subtitle menu is incomplete: {subtitle_labels}")

            window._select_track("aid", int(window._audio_tracks[0]["id"]))
            window._select_track("sid", int(window._subtitle_tracks[0]["id"]))

            window.speed_spin.setValue(0.95)
            window._step_speed(1)
            if abs(window.speed_spin.value() - 1.0) > 0.001:
                raise RuntimeError("Speed increment did not snap to 1.0x.")
            window.speed_spin.setValue(1.05)
            window._step_speed(-1)
            if abs(window.speed_spin.value() - 1.0) > 0.001:
                raise RuntimeError("Speed decrement did not snap to 1.0x.")
            window._set_speed(1.0)

            effect = Qt.UIEffect.UI_FadeMenu
            prior_effect = app.isEffectEnabled(effect)
            window.reduce_motion.setChecked(True)
            if app.isEffectEnabled(effect):
                raise RuntimeError("Reduce-motion did not disable Qt menu effects.")
            window.reduce_motion.setChecked(False)
            if app.isEffectEnabled(effect) != prior_effect:
                raise RuntimeError("Reduce-motion did not restore the prior Qt effect.")

            QTest.mouseClick(
                window.seek,
                Qt.MouseButton.LeftButton,
                pos=QPoint(round(window.seek.width() * 0.75), window.seek.height() // 2),
            )
            if window.seek.value() < 700:
                raise RuntimeError(
                    "Clicking the seek rail did not jump to that position: "
                    f"value={window.seek.value()}, width={window.seek.width()}."
                )
            if window._seeking:
                raise RuntimeError("Seek drag state was left active after mouse release.")

            was_paused = window._paused
            drag_y = window.seek.height() // 2
            drag_commands = []
            original_drag_command = window._backend.command

            def record_drag_command(*args: str) -> None:
                drag_commands.append(args)
                original_drag_command(*args)

            window._backend.command = record_drag_command
            QTest.mousePress(
                window.seek,
                Qt.MouseButton.LeftButton,
                pos=QPoint(round(window.seek.width() * 0.25), drag_y),
            )
            if (
                not window._seeking
                or not window._paused
                or window._backend.get_property_string("pause") != "yes"
            ):
                raise RuntimeError("Seeking did not pause playback while previewing.")
            QTest.mouseMove(
                window.seek,
                QPoint(round(window.seek.width() * 0.60), drag_y),
                120,
            )
            QTest.qWait(180)
            if not window.time_label.text().startswith("预览 "):
                raise RuntimeError("Seek preview time was not shown while dragging.")
            preview_seeks = [
                item
                for item in drag_commands
                if len(item) == 3 and item[0] == "seek" and item[2] == "absolute"
            ]
            if len(preview_seeks) < 2:
                raise RuntimeError(
                    f"Seek drag did not issue throttled preview seeks: {preview_seeks}."
                )
            QTest.mouseRelease(
                window.seek,
                Qt.MouseButton.LeftButton,
                pos=QPoint(round(window.seek.width() * 0.60), drag_y),
            )
            QTest.qWait(180)
            window._backend.command = original_drag_command
            if window._seeking or window._paused != was_paused:
                raise RuntimeError(
                    "Seek release did not clear dragging and restore prior playback state."
                )

            commands = []
            original_command = window._backend.command

            def record_command(*args: str) -> None:
                commands.append(args)
                original_command(*args)

            window._backend.command = record_command
            window._on_video_key_pressed(0x27, False)
            window._on_video_key_pressed(0x27, True)
            window._on_video_key_released(0x27)
            window._backend.command = original_command
            short_seeks = [item for item in commands if item and item[0] == "seek"]
            if len(short_seeks) != 1:
                raise RuntimeError(
                    f"Right-arrow short press should seek once, got {short_seeks}."
                )

            try:
                window._backend.command(
                    "af",
                    "set",
                    "rubberband=engine=finer,lavfi=[alimiter=limit=0.95]",
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Prebuilt libmpv cannot configure Rubber Band: {exc}"
                ) from exc
            window.pitch_mode.setCurrentIndex(1)
            window.pitch_mode.setCurrentIndex(0)
            window.speed_presets.setCurrentText("1.75x")
            window._add_custom_speed_preset()
            if not any(
                abs(float(window.speed_presets.itemData(index)) - 1.75) < 0.001
                for index in range(window.speed_presets.count())
                if window.speed_presets.itemData(index) is not None
            ):
                raise RuntimeError("Custom speed preset was not added.")
            window.speed_spin.setValue(0.5)
            # Regression: toggling fullscreen, speed drawer, menus, and resizing while playing must never deadlock
            window.speed_toggle_button.click()
            app.processEvents()
            if not window.speed_drawer.isVisible():
                raise RuntimeError("Speed drawer did not open when toggled.")
            window.fullscreen_button.click()
            app.processEvents()
            if not window.isFullScreen():
                raise RuntimeError("Fullscreen button did not enter fullscreen.")
            window._handle_escape()
            app.processEvents()
            if window.isFullScreen():
                raise RuntimeError("Escape did not exit fullscreen.")
            window.resize(960, 620)
            app.processEvents()
            window.video.keyPressed.emit(0x27, False)
            window.video.keyPressed.emit(0x27, True)
            QTimer.singleShot(350, check_temporary_speed)
        except Exception as exc:
            fail(exc)

    def check_temporary_speed() -> None:
        try:
            expected = float(window.hold_speed.currentData())
            if abs(window._speed - expected) > 0.05:
                raise RuntimeError(f"Long-hold speed was {window._speed}, expected {expected}.")
            window.video.keyReleased.emit(0x27)
            QTimer.singleShot(200, check_restored_speed)
        except Exception as exc:
            fail(exc)

    def check_restored_speed() -> None:
        nonlocal state_deadline
        try:
            if abs(window._speed - 0.5) > 0.05:
                raise RuntimeError(f"Previous speed was not restored: {window._speed}.")
            window._playlist = [str(media_path)]
            window._playlist_index = 0
            window._position = 1.25
            window.reduce_motion.setChecked(True)
            window._save_state()
            state_deadline = 40
            window.close()
            QTimer.singleShot(50, check_saved_json)
        except Exception as exc:
            fail(exc)

    def check_saved_json() -> None:
        nonlocal state_deadline, restored_window
        try:
            if state_path.exists():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if (
                    state.get("playlist") == [str(media_path)]
                    and state.get("position") == 1.25
                    and state.get("speed") == 0.5
                    and state.get("reduce_motion") is True
                    and 1.75 in state.get("speed_presets", [])
                ):
                    restored_window = MainWindow([])
                    restored_window.show()
                    QTimer.singleShot(300, check_restored_state)
                    return
            state_deadline -= 1
            if state_deadline <= 0:
                raise RuntimeError("Asynchronous playback JSON was not saved.")
            QTimer.singleShot(50, check_saved_json)
        except Exception as exc:
            fail(exc)

    def check_restored_state() -> None:
        nonlocal state_deadline
        try:
            if (
                restored_window
                and restored_window._current_path
                and Path(restored_window._current_path) == media_path
                and restored_window._position >= 1.2
                and abs(restored_window._speed - 0.5) < 0.05
                and restored_window.reduce_motion.isChecked()
                and not app.isEffectEnabled(Qt.UIEffect.UI_FadeMenu)
                and any(
                    restored_window.speed_presets.itemData(index) == 1.75
                    for index in range(restored_window.speed_presets.count())
                )
            ):
                print("UI smoke test: PASS")
                print(
                    "Track selection, speed snapping, seek rail clicks, Qt effect toggle, "
                    "drag preview/pause recovery, key repeat filtering, pitch modes, "
                    "temporary speed, reduce-motion persistence, async JSON, and resume verified."
                )
                restored_window.close()
                app.quit()
                return
            state_deadline -= 1
            if state_deadline <= 0:
                raise RuntimeError(
                    "Playback JSON was not restored (path, position, speed, or custom preset)."
                )
            QTimer.singleShot(100, check_restored_state)
        except Exception as exc:
            fail(exc)

    def fail(exc: Exception) -> None:
        failures.append(exc)
        window.close()
        app.quit()

    QTimer.singleShot(200, start_playback)
    app.exec()

    if previous_state_path is None:
        os.environ.pop("ECLIPSE_PLAYER_STATE_PATH", None)
    else:
        os.environ["ECLIPSE_PLAYER_STATE_PATH"] = previous_state_path
    temp_dir.cleanup()
    if failures:
        raise failures[0]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
