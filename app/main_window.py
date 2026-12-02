from __future__ import annotations

import logging
import math
import os
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDoubleValidator,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .json_store import JsonStateStore
from .mpv_backend import MpvBackend
from .video_surface import SeekSlider, VideoSurface

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, initial_files: list[str]) -> None:
        super().__init__()
        self.setWindowTitle("Eclipse Player")
        self.resize(1180, 740)
        self.setMinimumSize(760, 480)
        self.setAcceptDrops(True)

        self._backend: MpvBackend | None = None
        self._duration = 0.0
        self._position = 0.0
        self._volume = 100.0
        self._paused = True
        self._muted = False
        self._speed = 1.0
        self._seeking = False
        self._video_key: int | None = None
        self._video_key_long = False
        self._temporary_speed_active = False
        self._speed_before_hold = 1.0
        self._seek_video_path = ""
        self._seek_original_position = 0.0
        self._seek_resume_after = False
        self._seek_cancelling = False
        self._seek_preview_target = 0.0
        self._playlist: list[str] = []
        self._playlist_index = 0
        self._restore_position = 0.0
        self._restore_index: int | None = None
        self._current_path = ""
        self._preferences_dirty = False
        self._audio_tracks: list[dict] = []
        self._subtitle_tracks: list[dict] = []
        self._subtitle_delay = 0.0
        self._pending_state: dict = {}
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(QApplication.doubleClickInterval())
        self._click_timer.timeout.connect(self.toggle_pause)
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.setInterval(280)
        self._hold_timer.timeout.connect(self._start_temporary_speed)
        self._seek_preview_timer = QTimer(self)
        self._seek_preview_timer.setSingleShot(True)
        self._seek_preview_timer.setInterval(90)
        self._seek_preview_timer.timeout.connect(self._preview_seek_now)
        self._pending_open = initial_files
        state_path = os.environ.get("ECLIPSE_PLAYER_STATE_PATH")
        app_data = Path(
            os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        )
        self._state_store = JsonStateStore(
            Path(state_path)
            if state_path
            else app_data / "EclipsePlayer" / "playback.json",
            self,
        )
        self._state_store.loaded.connect(self._on_state_loaded)
        self._state_store.failed.connect(self._show_error)
        self._state_timer = QTimer(self)
        self._state_timer.setInterval(5000)
        self._state_timer.timeout.connect(self._save_state)

        root = QWidget()
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 12, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        self.brand = QLabel("ECLIPSE")
        self.brand.setObjectName("brand")
        self.file_label = QLabel("拖入媒体文件，或点击打开")
        self.file_label.setObjectName("fileLabel")
        self.file_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.reduce_motion = QCheckBox("减少动态效果")
        self.reduce_motion.setToolTip("关闭 Qt 菜单和控件的非必要过渡效果")
        self.reduce_motion.toggled.connect(self._set_reduce_motion)
        self.open_button = QPushButton("打开")
        self.open_button.setObjectName("openButton")
        self.open_button.clicked.connect(self.open_dialog)
        header.addWidget(self.brand)
        header.addStretch(1)
        header.addWidget(self.file_label, 1)
        header.addWidget(self.reduce_motion)
        header.addWidget(self.open_button)
        layout.addLayout(header)

        self.video = VideoSurface()
        self.video.filesDropped.connect(self.open_paths)
        layout.addWidget(self.video, 1)

        self.seek = SeekSlider()
        self.seek.setObjectName("seek")
        self.seek.setRange(0, 1000)
        self.seek.sliderPressed.connect(self._begin_seek)
        self.seek.sliderMoved.connect(self._on_seek_moved)
        self.seek.sliderReleased.connect(self._finish_seek)
        layout.addWidget(self.seek)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.play_button = QPushButton("播放")
        self.play_button.setObjectName("transportButton")
        self.play_button.clicked.connect(self.toggle_pause)
        self.stop_button = QPushButton("停止")
        self.stop_button.clicked.connect(self.stop)
        self.back_button = QPushButton("-5 秒")
        self.back_button.clicked.connect(lambda: self._seek_relative(-5))
        self.forward_button = QPushButton("+5 秒")
        self.forward_button.clicked.connect(lambda: self._seek_relative(5))
        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("timeLabel")
        self.audio_button = QToolButton()
        self.audio_button.setText("音轨")
        self.audio_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.audio_menu = QMenu(self.audio_button)
        self.audio_button.setMenu(self.audio_menu)
        self.audio_menu.aboutToShow.connect(self._rebuild_audio_menu)
        self.subtitle_button = QToolButton()
        self.subtitle_button.setText("字幕")
        self.subtitle_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.subtitle_menu = QMenu(self.subtitle_button)
        self.subtitle_button.setMenu(self.subtitle_menu)
        self.subtitle_menu.aboutToShow.connect(self._rebuild_subtitle_menu)
        self.volume_button = QPushButton("静音")
        self.volume_button.clicked.connect(self.toggle_mute)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("volume")
        self.volume_slider.setRange(0, 150)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(120)
        self.volume_slider.valueChanged.connect(self._set_volume)
        controls.addWidget(self.back_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.forward_button)
        controls.addSpacing(10)
        controls.addWidget(self.time_label)
        controls.addWidget(self.audio_button)
        controls.addWidget(self.subtitle_button)
        controls.addStretch(1)
        controls.addWidget(self.volume_button)
        controls.addWidget(self.volume_slider)
        layout.addLayout(controls)

        speed_controls = QHBoxLayout()
        speed_controls.setSpacing(6)
        self.speed_label = QLabel("速度")
        self.speed_label.setObjectName("sectionLabel")
        self.speed_down = QPushButton("-")
        self.speed_down.setObjectName("speedNudge")
        self.speed_down.setToolTip("降低播放速度")
        self.speed_down.setFixedWidth(34)
        self.speed_down.clicked.connect(lambda: self._step_speed(-1))
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setObjectName("speed")
        self.speed_spin.setRange(0.25, 4.0)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setValue(1.0)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setFixedWidth(82)
        self.speed_spin.setKeyboardTracking(False)
        self.speed_spin.valueChanged.connect(self._set_speed)
        self.speed_up = QPushButton("+")
        self.speed_up.setObjectName("speedNudge")
        self.speed_up.setToolTip("提高播放速度")
        self.speed_up.setFixedWidth(34)
        self.speed_up.clicked.connect(lambda: self._step_speed(1))
        self.speed_reset = QPushButton("1x")
        self.speed_reset.setObjectName("speedReset")
        self.speed_reset.setToolTip("重置为正常速度")
        self.speed_reset.setFixedWidth(42)
        self.speed_reset.clicked.connect(lambda: self._set_speed(1.0))
        self.speed_presets = QComboBox()
        self.speed_presets.setObjectName("compactCombo")
        self.speed_presets.setEditable(True)
        self.speed_presets.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.speed_presets.setMinimumWidth(110)
        self.speed_presets.setMaximumWidth(140)
        self.speed_presets.setToolTip("选择常用速度，或输入倍率后按 Enter 添加")
        preset_validator = QDoubleValidator(0.25, 4.0, 2, self.speed_presets)
        preset_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.speed_presets.lineEdit().setValidator(preset_validator)
        self.speed_presets.lineEdit().returnPressed.connect(
            self._add_custom_speed_preset
        )
        self.speed_presets.addItem("常用速度")
        for preset in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0):
            self.speed_presets.addItem(f"{preset:g}x", preset)
        self.speed_presets.currentIndexChanged.connect(self._select_speed_preset)
        self.speed_step = QComboBox()
        self.speed_step.setObjectName("compactCombo")
        self.speed_step.setMinimumWidth(98)
        self.speed_step.setMaximumWidth(110)
        self.speed_step.addItem("步进 0.10x", 0.1)
        self.speed_step.addItem("步进 0.25x", 0.25)
        self.pitch_enabled = QCheckBox("音高保持")
        self.pitch_enabled.setChecked(True)
        self.pitch_enabled.toggled.connect(self._apply_pitch_mode)
        self.pitch_mode = QComboBox()
        self.pitch_mode.setObjectName("compactCombo")
        self.pitch_mode.setMinimumWidth(82)
        self.pitch_mode.setMaximumWidth(94)
        self.pitch_mode.addItem("流畅", "scaletempo2")
        self.pitch_mode.addItem("人声", "rubberband")
        self.pitch_mode.setToolTip(
            "流畅：scaletempo2；人声清晰：Rubber Band"
        )
        self.pitch_mode.currentIndexChanged.connect(
            lambda _index: self._apply_pitch_mode()
        )
        self.hold_speed = QComboBox()
        self.hold_speed.setObjectName("compactCombo")
        self.hold_speed.setMinimumWidth(88)
        self.hold_speed.setMaximumWidth(98)
        self.hold_speed.setToolTip("按住视频区右方向键时临时使用")
        self.hold_speed.addItem("长按 2x", 2.0)
        self.hold_speed.addItem("长按 3x", 3.0)
        speed_controls.addWidget(self.speed_label)
        speed_controls.addWidget(self.speed_down)
        speed_controls.addWidget(self.speed_spin)
        speed_controls.addWidget(self.speed_up)
        speed_controls.addWidget(self.speed_reset)
        speed_controls.addWidget(self.speed_presets)
        speed_controls.addWidget(self.speed_step)
        speed_controls.addStretch(1)
        speed_controls.addWidget(self.pitch_enabled)
        speed_controls.addWidget(self.pitch_mode)
        speed_controls.addWidget(self.hold_speed)
        layout.addLayout(speed_controls)

        self.setCentralWidget(root)
        self._apply_style()
        self._set_reduce_motion(self.reduce_motion.isChecked())
        self._install_shortcuts()
        self.video.winId()
        self.video.clicked.connect(self._schedule_video_click)
        self.video.doubleClicked.connect(self._toggle_fullscreen)
        self.video.wheelDelta.connect(self._on_video_wheel)
        self.video.keyPressed.connect(self._on_video_key_pressed)
        self.video.keyReleased.connect(self._on_video_key_released)
        self._preference_controls = (
            self.volume_button,
            self.volume_slider,
            self.speed_down,
            self.speed_spin,
            self.speed_spin.lineEdit(),
            self.speed_up,
            self.speed_reset,
            self.speed_presets,
            self.speed_presets.lineEdit(),
            self.speed_step,
            self.pitch_enabled,
            self.pitch_mode,
            self.hold_speed,
            self.reduce_motion,
        )
        app = QApplication.instance()
        if app:
            app.installEventFilter(self)
        QTimer.singleShot(0, self._state_store.load_async)
        QTimer.singleShot(0, self._start_backend)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QWidget#root { background: #111315; color: #e7e9eb; }
            QLabel { color: #d7dadd; font-size: 13px; }
            QLabel#brand { color: #f1f3f4; font-size: 14px; font-weight: 700; }
            QLabel#fileLabel { color: #9da4aa; }
            QLabel#sectionLabel { color: #9da4aa; font-size: 12px; }
            QLabel#timeLabel { color: #b8bec4; font-family: Consolas; }
            QWidget#videoSurface { background: #08090a; border: 1px solid #262a2d; }
            QPushButton {
                background: #202428; color: #e6e9eb; border: 1px solid #343a3f;
                border-radius: 5px; padding: 7px 12px; min-width: 42px;
            }
            QPushButton:hover { background: #2c3338; border-color: #56616a; }
            QPushButton:pressed { background: #39434a; }
            QPushButton#openButton { background: #d5e4dd; color: #17221d; border: 0; font-weight: 600; }
            QPushButton#openButton:hover { background: #e6efe9; }
            QPushButton#transportButton { min-width: 58px; font-weight: 600; }
            QPushButton#speedNudge {
                min-width: 34px; max-width: 34px; padding: 4px 0;
            }
            QPushButton#speedReset {
                min-width: 42px; max-width: 42px; padding: 4px 0;
            }
            QToolButton {
                background: #202428; color: #d8dfe3; border: 1px solid #343a3f;
                border-radius: 4px; padding: 6px 9px;
            }
            QToolButton:hover { background: #2c3338; }
            QMenu {
                background: #1a1e21; color: #e6e9eb; border: 1px solid #343a3f;
                padding: 4px;
            }
            QMenu::item { padding: 6px 24px 6px 10px; }
            QMenu::item:selected { background: #2c3338; }
            QSlider::groove:horizontal { height: 4px; background: #343a3f; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #84b7a0; border-radius: 2px; }
            QSlider::handle:horizontal {
                width: 12px; margin: -5px 0; border-radius: 6px; background: #e2eee8;
            }
            QSlider#volume::handle:horizontal { width: 10px; border-radius: 5px; }
            QDoubleSpinBox, QComboBox {
                background: #1a1e21; color: #e6e9eb; border: 1px solid #343a3f;
                border-radius: 4px; padding: 5px 7px; min-height: 18px;
            }
            QComboBox#compactCombo { min-width: 78px; }
            QCheckBox { color: #cbd1d5; spacing: 6px; }
            QCheckBox::indicator {
                width: 14px; height: 14px; border: 1px solid #596168;
                border-radius: 3px; background: #1a1e21;
            }
            QCheckBox::indicator:checked {
                background: #84b7a0; border-color: #84b7a0;
            }
            """
        )

    def _install_shortcuts(self) -> None:
        bindings = (
            (Qt.Key.Key_Space, self.toggle_pause),
            (Qt.Key.Key_Left, lambda: self._seek_relative(-5)),
            (Qt.Key.Key_Right, lambda: self._seek_relative(5)),
            (Qt.Key.Key_Up, lambda: self.volume_slider.setValue(
                min(150, self.volume_slider.value() + 5)
            )),
            (Qt.Key.Key_Down, lambda: self.volume_slider.setValue(
                max(0, self.volume_slider.value() - 5)
            )),
        )
        self._shortcuts: list[QShortcut] = []
        for key, callback in bindings:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    def _start_backend(self) -> None:
        library = Path(__file__).resolve().parents[1] / "vendor" / "mpv" / "libmpv-2.dll"
        try:
            self._backend = MpvBackend(library, int(self.video.winId()))
        except Exception as exc:
            self.file_label.setText(f"Playback engine unavailable: {exc}")
            self.play_button.setEnabled(False)
            return
        self._backend.signals.event.connect(self._on_mpv_event)
        self._backend.signals.failed.connect(self._show_error)
        self.video.install_input_bridge()
        self._apply_pitch_mode()
        self._state_timer.start()
        if self._pending_state and not self._preferences_dirty:
            self._apply_saved_preferences(self._pending_state)
        if self._pending_open:
            pending = self._pending_open
            self._pending_open = []
            self.open_paths(pending)
        elif self._pending_state:
            self._restore_saved_state(self._pending_state)

    def _on_state_loaded(self, state: dict) -> None:
        state = self._sanitize_state(state)
        self._pending_state = state
        if self._backend and not self._preferences_dirty:
            self._apply_saved_preferences(state)
        if self._pending_open or self._playlist:
            return
        files = state.get("playlist")
        if not isinstance(files, list):
            return
        playlist = [
            str(Path(item).resolve())
            for item in files
            if isinstance(item, str) and Path(item).is_file()
        ]
        if not playlist:
            return
        self._pending_state = state
        if self._backend:
            self._restore_saved_state(state)

    @staticmethod
    def _sanitize_state(state: dict) -> dict:
        result = dict(state) if isinstance(state, dict) else {}

        def number(name: str, default: float, low: float, high: float) -> float:
            value = result.get(name, default)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return default
            value = float(value)
            if not math.isfinite(value):
                return default
            return max(low, min(high, value))

        index = result.get("index", 0)
        if isinstance(index, bool) or not isinstance(index, int):
            index = 0
        result["index"] = max(0, index)
        result["position"] = number("position", 0.0, 0.0, 86_400_000.0)
        result["speed"] = number("speed", 1.0, 0.25, 4.0)
        result["volume"] = round(number("volume", 100.0, 0.0, 150.0))
        result["subtitle_delay"] = number(
            "subtitle_delay", 0.0, -10.0, 10.0
        )
        if result.get("pitch_mode") not in ("scaletempo2", "rubberband"):
            result["pitch_mode"] = "scaletempo2"
        if not isinstance(result.get("pitch_enabled"), bool):
            result["pitch_enabled"] = True
        if not isinstance(result.get("reduce_motion"), bool):
            result["reduce_motion"] = False
        if result.get("speed_step") not in (0.1, 0.25):
            result["speed_step"] = 0.1
        if result.get("hold_speed") not in (2.0, 3.0):
            result["hold_speed"] = 2.0
        presets = result.get("speed_presets", [])
        if not isinstance(presets, list):
            presets = []
        normalized = []
        for item in presets:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                continue
            item = float(item)
            if math.isfinite(item) and 0.25 <= item <= 4.0 and item not in normalized:
                normalized.append(item)
        result["speed_presets"] = normalized
        playlist = result.get("playlist", [])
        result["playlist"] = (
            [item for item in playlist if isinstance(item, str)]
            if isinstance(playlist, list)
            else []
        )
        return result

    def _apply_saved_preferences(self, state: dict) -> None:
        if "speed" in state:
            self._set_speed(max(0.25, min(4.0, float(state["speed"]))))
        if "volume" in state:
            self.volume_slider.setValue(
                max(0, min(150, int(state["volume"])))
            )
        if self._backend and isinstance(state.get("muted"), bool):
            self._backend.command(
                "set", "mute", "yes" if state["muted"] else "no"
            )
        if "subtitle_delay" in state:
            self._subtitle_delay = max(
                -10.0, min(10.0, float(state["subtitle_delay"]))
            )
            if self._backend:
                self._backend.command(
                    "set", "sub-delay", f"{self._subtitle_delay:.2f}"
                )
        pitch_mode = state.get("pitch_mode")
        if pitch_mode in ("scaletempo2", "rubberband"):
            self.pitch_mode.blockSignals(True)
            self.pitch_mode.setCurrentIndex(
                self.pitch_mode.findData(pitch_mode)
            )
            self.pitch_mode.blockSignals(False)
        if isinstance(state.get("pitch_enabled"), bool):
            self.pitch_enabled.blockSignals(True)
            self.pitch_enabled.setChecked(state["pitch_enabled"])
            self.pitch_enabled.blockSignals(False)
        if isinstance(state.get("reduce_motion"), bool):
            self.reduce_motion.blockSignals(True)
            self.reduce_motion.setChecked(state["reduce_motion"])
            self.reduce_motion.blockSignals(False)
            self._set_reduce_motion(state["reduce_motion"])
        for name, control in (
            ("speed_step", self.speed_step),
            ("hold_speed", self.hold_speed),
        ):
            if name in state:
                index = control.findData(state[name])
                if index >= 0:
                    control.setCurrentIndex(index)
        presets = state.get("speed_presets")
        if isinstance(presets, list):
            self.speed_presets.blockSignals(True)
            self.speed_presets.clear()
            self.speed_presets.addItem("常用速度")
            for item in presets:
                try:
                    value = float(item)
                except (TypeError, ValueError):
                    continue
                if 0.25 <= value <= 4.0:
                    self.speed_presets.addItem(f"{value:g}x", value)
            self.speed_presets.setCurrentIndex(0)
            self.speed_presets.blockSignals(False)
        if self._backend:
            self._apply_pitch_mode()

    def _restore_saved_state(self, state: dict) -> None:
        files = state.get("playlist", [])
        playlist = [
            str(Path(item).resolve())
            for item in files
            if isinstance(item, str) and Path(item).is_file()
        ]
        if not playlist:
            return
        index = max(0, min(len(playlist) - 1, int(state.get("index", 0))))
        self._playlist = playlist
        self._playlist_index = index
        self._restore_position = state["position"]
        self._restore_index = index
        self._pending_state = state
        self._queue_playlist(playlist, index)

    def _queue_playlist(self, files: list[str], index: int = 0) -> None:
        if not self._backend or not files:
            return
        self._playlist = files
        self._playlist_index = max(0, min(len(files) - 1, index))
        try:
            self._backend.load(files[0])
            for path in files[1:]:
                self._backend.command("loadfile", path, "append")
            if self._playlist_index:
                self._backend.command(
                    "set", "playlist-pos", str(self._playlist_index)
                )
            self.file_label.setText(Path(files[self._playlist_index]).name)
            if self._playlist_index != index or self._restore_position <= 0:
                self._pending_state = {}
        except Exception as exc:
            self._show_error(str(exc))

    def _save_state(self) -> None:
        self._state_store.save_async(
            {
                "version": 1,
                "playlist": self._playlist,
                "index": self._playlist_index,
                "position": round(self._position, 3),
                "volume": self.volume_slider.value(),
                "muted": self._muted,
                "speed": round(self._speed, 3),
                "subtitle_delay": round(self._subtitle_delay, 3),
                "pitch_enabled": self.pitch_enabled.isChecked(),
                "pitch_mode": self.pitch_mode.currentData(),
                "reduce_motion": self.reduce_motion.isChecked(),
                "speed_step": self.speed_step.currentData(),
                "hold_speed": self.hold_speed.currentData(),
                "speed_presets": [
                    self.speed_presets.itemData(index)
                    for index in range(self.speed_presets.count())
                    if self.speed_presets.itemData(index) is not None
                ],
            }
        )

    def _schedule_video_click(self) -> None:
        self._click_timer.start()

    def _toggle_fullscreen(self) -> None:
        self._click_timer.stop()
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_video_wheel(self, delta: int) -> None:
        self._mark_preferences_touched()
        step = 5 if delta > 0 else -5
        self.volume_slider.setValue(
            max(0, min(150, self.volume_slider.value() + step))
        )

    def _on_video_key_pressed(self, key: int, auto_repeat: bool) -> None:
        if auto_repeat:
            return
        if key == 0x20:
            self.toggle_pause()
            return
        if key == 0x27 and self._video_key is None:
            self._video_key = key
            self._video_key_long = False
            self._hold_timer.start()
        elif key in (0x25, 0x26, 0x28):
            if key in (0x26, 0x28):
                self._mark_preferences_touched()
            self._complete_short_video_key(key)

    def _on_video_key_released(self, key: int) -> None:
        if key != self._video_key:
            return
        self._hold_timer.stop()
        if self._temporary_speed_active:
            self._temporary_speed_active = False
            self._set_speed(self._speed_before_hold)
        elif not self._video_key_long:
            self._complete_short_video_key(key)
        self._video_key = None
        self._video_key_long = False

    def _complete_short_video_key(self, key: int) -> None:
        if key == 0x25:
            self._seek_relative(-5)
        elif key == 0x27:
            self._seek_relative(5)
        elif key == 0x26:
            self.volume_slider.setValue(min(150, self.volume_slider.value() + 5))
        elif key == 0x28:
            self.volume_slider.setValue(max(0, self.volume_slider.value() - 5))

    def _start_temporary_speed(self) -> None:
        if self._video_key != 0x27 or not self._backend:
            return
        self._video_key_long = True
        self._speed_before_hold = self._speed
        self._temporary_speed_active = True
        self._set_speed(float(self.hold_speed.currentData()))

    def _step_speed(self, direction: int) -> None:
        step = float(self.speed_step.currentData())
        current = round(self.speed_spin.value(), 2)
        target = round(current + direction * step, 2)
        if direction > 0 and current < 1.0 < target:
            target = 1.0
        elif direction < 0 and current > 1.0 > target:
            target = 1.0
        self.speed_spin.setValue(max(0.25, min(4.0, target)))

    def _select_speed_preset(self, index: int) -> None:
        preset = self.speed_presets.itemData(index)
        if preset is not None:
            self.speed_spin.setValue(float(preset))

    def _add_custom_speed_preset(self) -> None:
        text = self.speed_presets.currentText().strip().lower().removesuffix("x")
        try:
            value = float(text)
        except ValueError:
            self.speed_presets.setCurrentIndex(0)
            return
        if not 0.25 <= value <= 4.0:
            self.speed_presets.setCurrentIndex(0)
            return
        index = next(
            (
                i
                for i in range(self.speed_presets.count())
                if self.speed_presets.itemData(i) is not None
                and abs(float(self.speed_presets.itemData(i)) - value) < 0.005
            ),
            -1,
        )
        if index < 0:
            self.speed_presets.addItem(f"{value:g}x", value)
            index = self.speed_presets.count() - 1
        self.speed_presets.setCurrentIndex(index)

    def _set_speed(self, value: float) -> None:
        self._speed = max(0.25, min(4.0, float(value)))
        if self.speed_spin.value() != self._speed:
            self.speed_spin.blockSignals(True)
            self.speed_spin.setValue(self._speed)
            self.speed_spin.blockSignals(False)
        if self._backend:
            try:
                self._backend.command("set", "speed", f"{self._speed:.3f}")
            except Exception as exc:
                self._show_error(str(exc))

    def _set_reduce_motion(self, enabled: bool) -> None:
        app = QApplication.instance()
        if not app:
            return
        effects = (
            Qt.UIEffect.UI_AnimateCombo,
            Qt.UIEffect.UI_AnimateMenu,
            Qt.UIEffect.UI_AnimateToolBox,
            Qt.UIEffect.UI_AnimateTooltip,
            Qt.UIEffect.UI_FadeMenu,
            Qt.UIEffect.UI_FadeTooltip,
            Qt.UIEffect.UI_General,
        )
        if not hasattr(self, "_default_effects"):
            self._default_effects = {
                effect: app.isEffectEnabled(effect) for effect in effects
            }
        for effect in effects:
            app.setEffectEnabled(
                effect,
                False if enabled else self._default_effects[effect],
            )

    def _apply_pitch_mode(self, *_args) -> None:
        if not self._backend:
            return
        try:
            mode = self.pitch_mode.currentData()
            if not self.pitch_enabled.isChecked():
                self._backend.command(
                    "af", "set", "lavfi=[alimiter=limit=0.95]"
                )
                self._backend.command("set", "audio-pitch-correction", "no")
            elif mode == "rubberband":
                self._backend.command("set", "audio-pitch-correction", "no")
                self._backend.command(
                    "af",
                    "set",
                    "rubberband=engine=finer,lavfi=[alimiter=limit=0.95]",
                )
            else:
                self._backend.command(
                    "af", "set", "lavfi=[alimiter=limit=0.95]"
                )
                self._backend.command("set", "audio-pitch-correction", "yes")
        except Exception as exc:
            self._show_error(str(exc))

    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开媒体",
            str(Path.home()),
            "媒体文件 (*.mp4 *.mkv *.avi *.mov *.flv *.webm *.ts *.wmv *.rmvb *.mp3 *.flac *.wav *.m4a *.ogg);;所有文件 (*)",
        )
        if path:
            self.open_paths([path])

    def open_paths(self, paths: list[str]) -> None:
        files = [str(Path(path).resolve()) for path in paths if Path(path).is_file()]
        if not files:
            folders = [Path(path) for path in paths if Path(path).is_dir()]
            if folders:
                media_exts = {
                    ".mp4", ".mkv", ".avi", ".mov", ".flv", ".webm", ".ts",
                    ".wmv", ".rmvb", ".mp3", ".flac", ".wav", ".m4a", ".ogg",
                }
                files = sorted(
                    str(item.resolve())
                    for item in folders[0].iterdir()
                    if item.is_file() and item.suffix.lower() in media_exts
                )
        if not files:
            return
        self._cancel_seek(restore_position=False, resume_initial=False)
        self._playlist = files
        self._playlist_index = 0
        self._restore_position = 0.0
        self._restore_index = None
        if not self._backend:
            self._pending_open = files
            return
        self._queue_playlist(files)

    def _rebuild_audio_menu(self) -> None:
        self.audio_menu.clear()
        if not self._audio_tracks:
            empty = self.audio_menu.addAction("无音轨")
            empty.setEnabled(False)
            return
        group = QActionGroup(self.audio_menu)
        group.setExclusive(True)
        for track in self._audio_tracks:
            track_id = int(track.get("id", -1))
            action = QAction(self._track_label(track, "音轨"), self.audio_menu)
            action.setCheckable(True)
            action.setChecked(bool(track.get("selected")))
            group.addAction(action)
            action.triggered.connect(
                lambda _checked=False, value=track_id: self._select_track(
                    "aid", value
                )
            )
            self.audio_menu.addAction(action)

    def _rebuild_subtitle_menu(self) -> None:
        self.subtitle_menu.clear()
        group = QActionGroup(self.subtitle_menu)
        group.setExclusive(True)
        selected = any(track.get("selected") for track in self._subtitle_tracks)
        off = QAction("关闭字幕", self.subtitle_menu)
        off.setCheckable(True)
        off.setChecked(not selected)
        group.addAction(off)
        off.triggered.connect(lambda: self._select_track("sid", "no"))
        self.subtitle_menu.addAction(off)
        if self._subtitle_tracks:
            self.subtitle_menu.addSeparator()
            for track in self._subtitle_tracks:
                track_id = int(track.get("id", -1))
                action = QAction(self._track_label(track, "字幕"), self.subtitle_menu)
                action.setCheckable(True)
                action.setChecked(bool(track.get("selected")))
                group.addAction(action)
                action.triggered.connect(
                    lambda _checked=False, value=track_id: self._select_track(
                        "sid", value
                    )
                )
                self.subtitle_menu.addAction(action)
        else:
            empty = QAction("无字幕轨", self.subtitle_menu)
            empty.setEnabled(False)
            self.subtitle_menu.addAction(empty)
        self.subtitle_menu.addSeparator()
        self.subtitle_menu.addAction(
            "加载外挂字幕…", self._choose_external_subtitle
        )
        delay = self.subtitle_menu.addMenu(
            f"字幕延迟  {self._subtitle_delay:+.1f}s"
        )
        delay.addAction("提前 0.1 秒", lambda: self._adjust_subtitle_delay(-0.1))
        delay.addAction("延后 0.1 秒", lambda: self._adjust_subtitle_delay(0.1))
        delay.addAction("重置延迟", lambda: self._adjust_subtitle_delay(-self._subtitle_delay))

    @staticmethod
    def _track_label(track: dict, fallback: str) -> str:
        title = str(track.get("title") or track.get("lang") or f"{fallback} {track.get('id', '')}")
        codec = track.get("codec")
        if codec and str(codec).casefold() not in title.casefold():
            title = f"{title} · {codec}"
        if track.get("external"):
            title = f"{title} · 外挂"
        return title

    def _select_track(self, property_name: str, track_id: int | str) -> None:
        if self._backend:
            try:
                self._backend.command("set", property_name, str(track_id))
            except Exception as exc:
                self._show_error(str(exc))

    def _choose_external_subtitle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "加载外挂字幕",
            str(Path.home()),
            "字幕文件 (*.srt *.ass *.ssa *.vtt);;所有文件 (*)",
        )
        if path and self._backend:
            try:
                self._backend.command("sub-add", str(Path(path).resolve()), "select")
            except Exception as exc:
                self._show_error(str(exc))

    def _adjust_subtitle_delay(self, delta: float) -> None:
        self._mark_preferences_touched()
        self._subtitle_delay = max(
            -10.0, min(10.0, self._subtitle_delay + delta)
        )
        if self._backend:
            try:
                self._backend.command(
                    "set", "sub-delay", f"{self._subtitle_delay:.2f}"
                )
            except Exception as exc:
                self._show_error(str(exc))

    def _on_mpv_event(self, name: str, value: object) -> None:
        if name == "time-pos" and isinstance(value, (float, int)):
            self._position = float(value)
        elif name == "duration" and isinstance(value, (float, int)):
            self._duration = float(value)
        elif name == "pause" and isinstance(value, bool):
            self._paused = value
            self.play_button.setText("播放" if value else "暂停")
        elif name == "volume" and isinstance(value, (float, int)):
            self._volume = float(value)
            self.volume_slider.blockSignals(True)
            self.volume_slider.setValue(round(self._volume))
            self.volume_slider.blockSignals(False)
        elif name == "speed" and isinstance(value, (float, int)):
            self._speed = float(value)
            self.speed_spin.blockSignals(True)
            self.speed_spin.setValue(self._speed)
            self.speed_spin.blockSignals(False)
        elif name == "mute" and isinstance(value, bool):
            self._muted = value
            self.volume_button.setText("取消静音" if value else "静音")
        elif name == "track-list" and isinstance(value, list):
            tracks = [track for track in value if isinstance(track, dict)]
            self._audio_tracks = [
                track for track in tracks if track.get("type") == "audio"
            ]
            self._subtitle_tracks = [
                track for track in tracks if track.get("type") == "sub"
            ]
        elif name == "playlist-pos" and isinstance(value, int) and value >= 0:
            if self._playlist:
                self._playlist_index = min(value, len(self._playlist) - 1)
        elif name == "path" and isinstance(value, str):
            if (
                self._seeking
                and self._seek_video_path
                and os.path.normcase(os.path.abspath(value))
                != os.path.normcase(os.path.abspath(self._seek_video_path))
            ):
                self._cancel_seek(restore_position=False, resume_initial=False)
            self._current_path = value
            normalized = os.path.normcase(os.path.abspath(value))
            for index, item in enumerate(self._playlist):
                if os.path.normcase(os.path.abspath(item)) == normalized:
                    self._playlist_index = index
                    break
            if value:
                self.file_label.setText(Path(value).name)
        elif name == "file-loaded":
            self._paused = False
            self.play_button.setText("暂停")
            if (
                self._backend
                and self._restore_position > 0
                and self._playlist_index == self._restore_index
            ):
                try:
                    if not self._preferences_dirty:
                        self._apply_saved_preferences(self._pending_state)
                    self._backend.command(
                        "seek",
                        f"{self._restore_position:.3f}",
                        "absolute+exact",
                    )
                    self._restore_position = 0.0
                    self._restore_index = None
                    self._pending_state = {}
                except Exception as exc:
                    self._show_error(str(exc))
        elif name == "end-file":
            self._update_time()
        self._update_time()

    def _update_time(self) -> None:
        if self._duration > 0 and not self._seeking:
            self.seek.setValue(round(self._position / self._duration * 1000))
        if self._seeking:
            self.time_label.setText(
                f"预览 {self._format_time(self._seek_preview_target)} / "
                f"{self._format_time(self._duration)}"
            )
        else:
            self.time_label.setText(
                f"{self._format_time(self._position)} / "
                f"{self._format_time(self._duration)}"
            )

    @staticmethod
    def _format_time(seconds: float) -> str:
        value = max(0, int(seconds))
        return f"{value // 60:02d}:{value % 60:02d}"

    def _begin_seek(self) -> None:
        if self._seek_cancelling or self._seeking:
            return
        self._seeking = True
        self._seek_video_path = self._current_path
        self._seek_original_position = self._position
        self._seek_resume_after = not self._paused
        self._seek_preview_target = self._seek_target()
        if self._backend and not self._paused:
            try:
                self._backend.command("set", "pause", "yes")
                self._paused = True
                self.play_button.setText("播放")
            except Exception as exc:
                self._show_error(str(exc))
        self._preview_seek_now()
        self._update_time()

    def _seek_target(self) -> float:
        if self._duration <= 0:
            return 0.0
        return max(
            0.0,
            min(self._duration, self.seek.value() / 1000 * self._duration),
        )

    def _on_seek_moved(self, _value: int) -> None:
        if not self._seeking:
            return
        self._seek_preview_target = self._seek_target()
        self._update_time()
        if not self._seek_preview_timer.isActive():
            self._seek_preview_timer.start()

    def _preview_seek_now(self) -> None:
        if not self._seeking or not self._backend or self._duration <= 0:
            return
        if (
            self._seek_video_path
            and self._current_path
            and os.path.normcase(os.path.abspath(self._current_path))
            != os.path.normcase(os.path.abspath(self._seek_video_path))
        ):
            return
        self._seek_preview_target = self._seek_target()
        try:
            self._backend.command(
                "seek", f"{self._seek_preview_target:.3f}", "absolute"
            )
        except Exception as exc:
            self._show_error(str(exc))

    def _finish_seek(self) -> None:
        self._seek_preview_timer.stop()
        if self._seek_cancelling or not self._seeking:
            return
        resume = self._seek_resume_after
        path = self._seek_video_path
        self._seeking = False
        self._seek_video_path = ""
        if self._backend and self._duration > 0 and self._same_seek_file(path):
            target = self._seek_target()
            self._position = target
            try:
                self._backend.command("seek", f"{target:.3f}", "absolute+exact")
                if resume:
                    self._backend.command("set", "pause", "no")
                    self._paused = False
                    self.play_button.setText("暂停")
            except Exception as exc:
                self._show_error(str(exc))
        self._update_time()

    def _same_seek_file(self, path: str) -> bool:
        if not path or not self._current_path:
            return True
        return os.path.normcase(os.path.abspath(path)) == os.path.normcase(
            os.path.abspath(self._current_path)
        )

    def _cancel_seek(
        self, *, restore_position: bool, resume_initial: bool
    ) -> None:
        if not self._seeking:
            return
        self._seek_preview_timer.stop()
        self._seek_cancelling = True
        original_position = self._seek_original_position
        path = self._seek_video_path
        was_playing = self._seek_resume_after
        self._seeking = False
        self._seek_video_path = ""
        if self.seek.isSliderDown():
            self.seek.setSliderDown(False)
        self._seek_cancelling = False
        if self._backend and self._duration > 0 and self._same_seek_file(path):
            try:
                if restore_position:
                    self._backend.command(
                        "seek", f"{original_position:.3f}", "absolute+exact"
                    )
                if resume_initial and was_playing:
                    self._backend.command("set", "pause", "no")
                    self._paused = False
                    self.play_button.setText("暂停")
            except Exception as exc:
                self._show_error(str(exc))
        if restore_position:
            value = (
                round(original_position / self._duration * 1000)
                if self._duration > 0
                else 0
            )
            self.seek.setValue(value)
        self._update_time()

    def _seek_relative(self, seconds: int) -> None:
        if self._backend:
            try:
                self._backend.command("seek", str(seconds), "relative+exact")
            except Exception as exc:
                self._show_error(str(exc))

    def toggle_pause(self) -> None:
        if self._backend:
            try:
                desired_paused = not self._paused
                self._backend.command(
                    "set", "pause", "yes" if desired_paused else "no"
                )
                self._paused = desired_paused
                self.play_button.setText("播放" if desired_paused else "暂停")
                if self._seeking:
                    self._seek_resume_after = not desired_paused
            except Exception as exc:
                self._show_error(str(exc))

    def stop(self) -> None:
        if not self._backend:
            return
        self._cancel_seek(restore_position=False, resume_initial=False)
        try:
            self._backend.command("stop")
            self._position = 0.0
            self._duration = 0.0
            self.seek.setValue(0)
            self.time_label.setText("00:00 / 00:00")
            self.play_button.setText("播放")
            self._paused = True
        except Exception as exc:
            self._show_error(str(exc))

    def toggle_mute(self) -> None:
        if self._backend:
            try:
                self._backend.command("cycle", "mute")
            except Exception as exc:
                self._show_error(str(exc))

    def _set_volume(self, value: int) -> None:
        if self._backend:
            try:
                self._backend.command("set", "volume", str(value))
            except Exception as exc:
                self._show_error(str(exc))

    def _show_error(self, message: str) -> None:
        logger.warning("%s", message)
        self.file_label.setText(message)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.ApplicationDeactivate:
            self._hold_timer.stop()
            self._cancel_seek(restore_position=True, resume_initial=True)
            if self._temporary_speed_active:
                self._temporary_speed_active = False
                self._set_speed(self._speed_before_hold)
            self._video_key = None
            self._video_key_long = False
        elif (
            watched in self._preference_controls
            and event.type()
            in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.KeyPress,
                QEvent.Type.Wheel,
                QEvent.Type.InputMethod,
            )
        ):
            self._mark_preferences_touched()
        elif (
            event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down)
            and isinstance(watched, QWidget)
            and (watched is self or self.isAncestorOf(watched))
        ):
            self._mark_preferences_touched()
        return super().eventFilter(watched, event)

    def _mark_preferences_touched(self) -> None:
        self._preferences_dirty = True

    def dragEnterEvent(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.open_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    def closeEvent(self, event) -> None:
        self._hold_timer.stop()
        self._click_timer.stop()
        self._cancel_seek(restore_position=False, resume_initial=False)
        self._state_timer.stop()
        if self._temporary_speed_active:
            self._set_speed(self._speed_before_hold)
            self._temporary_speed_active = False
        self._save_state()
        self._state_store.close()
        self.video.remove_input_bridge()
        if self._backend:
            self._backend.close()
            self._backend = None
        super().closeEvent(event)
