from __future__ import annotations

import logging
import math
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDesktopServices,
    QDoubleValidator,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from .icons import (
    audio_track_icon,
    chevron_icon,
    eclipse_app_icon,
    fullscreen_icon,
    open_folder_icon,
    pause_icon,
    play_icon,
    playlist_icon,
    skip_back_icon,
    skip_forward_icon,
    sliders_icon,
    stop_icon,
    subtitle_icon,
    volume_icon,
)
from .json_store import JsonStateStore
from .mpv_backend import MpvBackend
from .paths import default_state_path, resolve_libmpv_path
from .video_surface import SeekSlider, VideoSurface
from .widgets import (
    EclipseBrandBadge,
    VolumeSlider,
    WarmCheckBox,
    WarmComboBox,
    WarmDoubleSpinBox,
)
from .win32_window import apply_dark_titlebar

logger = logging.getLogger(__name__)


def _make_divider() -> QFrame:
    divider = QFrame()
    divider.setObjectName("hairlineDivider")
    divider.setFixedSize(1, 16)
    return divider


class MainWindow(QMainWindow):
    def __init__(self, initial_files: list[str]) -> None:
        super().__init__()
        self.setWindowTitle("Eclipse Player")
        self.setWindowIcon(eclipse_app_icon())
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
        self._display_title = ""
        self._is_error_status = False
        self._preferences_dirty = False
        self._audio_tracks: list[dict] = []
        self._subtitle_tracks: list[dict] = []
        self._subtitle_delay = 0.0
        self._pending_state: dict = {}
        self._dwm_styled = False

        # Cached vector icons for fast state transitions
        self._icon_play = play_icon("#141413", 15)
        self._icon_pause = pause_icon("#141413", 15)
        self._icon_vol_high = volume_icon("high", "#d6d2c9", 17)
        self._icon_vol_low = volume_icon("low", "#d6d2c9", 17)
        self._icon_vol_mute = volume_icon("mute", "#a6a198", 17)
        self._icon_fs_enter = fullscreen_icon(False, "#c5c0b7", 15)
        self._icon_fs_exit = fullscreen_icon(True, "#e8e5de", 15)
        self._icon_chev_down = chevron_icon("down", "#9e9990", 11)
        self._icon_chev_up = chevron_icon("up", "#d97757", 11)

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

        self._state_path = default_state_path()
        self._state_store = JsonStateStore(self._state_path, self)
        self._state_store.loaded.connect(self._on_state_loaded)
        self._state_store.failed.connect(self._show_error)
        self._state_timer = QTimer(self)
        self._state_timer.setInterval(5000)
        self._state_timer.timeout.connect(self._save_state)

        self._build_ui()
        self._apply_style()
        self._sync_speed_indicator()
        self._sync_volume_display()
        self._set_reduce_motion(self.reduce_motion.isChecked())
        self._install_shortcuts()

        self.video.winId()
        self.video.clicked.connect(self._schedule_video_click)
        self.video.doubleClicked.connect(
            lambda: QTimer.singleShot(0, self._toggle_fullscreen)
        )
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

        self.video.setFocus()
        apply_dark_titlebar(int(self.winId()))
        QTimer.singleShot(0, self._state_store.load_async)
        QTimer.singleShot(0, self._start_backend)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self._root_layout = QVBoxLayout(root)
        self._root_layout.setContentsMargins(16, 10, 16, 14)
        self._root_layout.setSpacing(10)

        # --- Quiet Header ---
        self.header_widget = QWidget()
        self.header_widget.setObjectName("headerBar")
        header = QHBoxLayout(self.header_widget)
        header.setContentsMargins(2, 0, 2, 2)
        header.setSpacing(10)

        self.brand_badge = EclipseBrandBadge(20)
        self.brand = QLabel("ECLIPSE")
        self.brand.setObjectName("brand")
        self._brand_slash = QLabel("/")
        self._brand_slash.setObjectName("brandSlash")

        self.file_label = QLabel("拖入视频文件，或点击打开")
        self.file_label.setObjectName("fileLabel")
        self.file_label.setProperty("state", "idle")
        self.file_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.file_label.setMinimumWidth(0)
        self.file_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.playlist_button = QToolButton()
        self.playlist_button.setObjectName("ghostPill")
        self.playlist_button.setIcon(playlist_icon("#c5c0b7", 14))
        self.playlist_button.setIconSize(QSize(14, 14))
        self.playlist_button.setText("列表")
        self.playlist_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.playlist_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.playlist_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.playlist_menu = QMenu(self.playlist_button)
        self.playlist_button.setMenu(self.playlist_menu)
        self.playlist_menu.aboutToShow.connect(self._rebuild_playlist_menu)
        self.playlist_button.hide()

        self.reduce_motion = WarmCheckBox("减少动态效果")
        self.reduce_motion.setToolTip("关闭 Qt 菜单和控件的非必要过渡效果")
        self.reduce_motion.toggled.connect(self._set_reduce_motion)

        self.settings_button = QToolButton()
        self.settings_button.setObjectName("ghostIconButton")
        self.settings_button.setIcon(sliders_icon("#b8b3aa", 15))
        self.settings_button.setIconSize(QSize(15, 15))
        self.settings_button.setToolTip("偏好与快捷键")
        self.settings_button.setFixedSize(32, 30)
        self.settings_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.settings_menu = QMenu(self.settings_button)
        self._populate_settings_menu()
        self.settings_button.setMenu(self.settings_menu)

        self.open_button = QPushButton("打开")
        self.open_button.setObjectName("openButton")
        self.open_button.setIcon(open_folder_icon("#f2f0ea", 14))
        self.open_button.setIconSize(QSize(14, 14))
        self.open_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.setToolTip("选择本地视频或音频文件")
        self.open_button.clicked.connect(self.open_dialog)

        header.addWidget(self.brand_badge)
        header.addWidget(self.brand)
        header.addWidget(self._brand_slash)
        header.addWidget(self.file_label, 1)
        header.addWidget(self.playlist_button)
        header.addWidget(self.settings_button)
        header.addWidget(self.open_button)
        self._root_layout.addWidget(self.header_widget)

        # --- Video Stage ---
        self.video_frame = QFrame()
        self.video_frame.setObjectName("videoFrame")
        self._video_frame_layout = QVBoxLayout(self.video_frame)
        self._video_frame_layout.setContentsMargins(1, 1, 1, 1)
        self._video_frame_layout.setSpacing(0)
        self.video = VideoSurface()
        self.video.filesDropped.connect(self.open_paths)
        self._video_frame_layout.addWidget(self.video, 1)
        self._root_layout.addWidget(self.video_frame, 1)

        # --- Elevated Warm Control Deck ---
        self.control_deck = QFrame()
        self.control_deck.setObjectName("controlDeck")
        deck_layout = QVBoxLayout(self.control_deck)
        deck_layout.setContentsMargins(14, 8, 14, 10)
        deck_layout.setSpacing(6)

        self.seek = SeekSlider()
        self.seek.setObjectName("seek")
        self.seek.setRange(0, 1000)
        self.seek.set_hover_formatter(self._format_hover_time)
        self.seek.sliderPressed.connect(self._begin_seek)
        self.seek.sliderMoved.connect(self._on_seek_moved)
        self.seek.sliderReleased.connect(self._finish_seek)
        deck_layout.addWidget(self.seek)

        # Primary Transport Row
        controls = QHBoxLayout()
        controls.setContentsMargins(2, 0, 2, 0)
        controls.setSpacing(5)

        self.back_button = QPushButton()
        self.back_button.setObjectName("ghostIconButton")
        self.back_button.setIcon(skip_back_icon("#d6d2c9", 18))
        self.back_button.setIconSize(QSize(18, 18))
        self.back_button.setFixedSize(32, 32)
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip("快退 5 秒 (←)")
        self.back_button.setAccessibleName("快退 5 秒")
        self.back_button.clicked.connect(lambda: self._seek_relative(-5))

        self.play_button = QPushButton()
        self.play_button.setObjectName("transportButton")
        self.play_button.setIcon(self._icon_play)
        self.play_button.setIconSize(QSize(15, 15))
        self.play_button.setFixedSize(36, 36)
        self.play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_button.setToolTip("播放 (Space)")
        self.play_button.setAccessibleName("播放")
        self.play_button.clicked.connect(self.toggle_pause)

        self.forward_button = QPushButton()
        self.forward_button.setObjectName("ghostIconButton")
        self.forward_button.setIcon(skip_forward_icon("#d6d2c9", 18))
        self.forward_button.setIconSize(QSize(18, 18))
        self.forward_button.setFixedSize(32, 32)
        self.forward_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.forward_button.setToolTip("快进 5 秒 (→，长按临时倍速)")
        self.forward_button.setAccessibleName("快进 5 秒")
        self.forward_button.clicked.connect(lambda: self._seek_relative(5))

        self.stop_button = QPushButton()
        self.stop_button.setObjectName("ghostIconButton")
        self.stop_button.setIcon(stop_icon("#9e9990", 14))
        self.stop_button.setIconSize(QSize(14, 14))
        self.stop_button.setFixedSize(30, 30)
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setToolTip("停止")
        self.stop_button.setAccessibleName("停止")
        self.stop_button.clicked.connect(self.stop)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("timeLabel")
        self.time_label.setProperty("previewing", False)
        self.time_label.setMinimumWidth(118)
        self.time_label.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred
        )

        self.audio_button = QToolButton()
        self.audio_button.setObjectName("ghostPill")
        self.audio_button.setIcon(audio_track_icon("#c5c0b7", 14))
        self.audio_button.setIconSize(QSize(14, 14))
        self.audio_button.setText("音轨")
        self.audio_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.audio_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.audio_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.audio_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.audio_menu = QMenu(self.audio_button)
        self.audio_button.setMenu(self.audio_menu)
        self.audio_menu.aboutToShow.connect(self._rebuild_audio_menu)

        self.subtitle_button = QToolButton()
        self.subtitle_button.setObjectName("ghostPill")
        self.subtitle_button.setIcon(subtitle_icon("#c5c0b7", 14))
        self.subtitle_button.setIconSize(QSize(14, 14))
        self.subtitle_button.setText("字幕")
        self.subtitle_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.subtitle_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.subtitle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.subtitle_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self.subtitle_menu = QMenu(self.subtitle_button)
        self.subtitle_button.setMenu(self.subtitle_menu)
        self.subtitle_menu.aboutToShow.connect(self._rebuild_subtitle_menu)

        self.speed_toggle_button = QPushButton("1.00x ")
        self.speed_toggle_button.setObjectName("speedToggle")
        self.speed_toggle_button.setCheckable(True)
        self.speed_toggle_button.setIcon(self._icon_chev_down)
        self.speed_toggle_button.setIconSize(QSize(11, 11))
        self.speed_toggle_button.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft
        )
        self.speed_toggle_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.speed_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_toggle_button.setToolTip("展开 / 收起倍速与音高控制")
        self.speed_toggle_button.toggled.connect(self._toggle_speed_drawer)

        self.volume_button = QPushButton()
        self.volume_button.setObjectName("ghostIconButton")
        self.volume_button.setIcon(self._icon_vol_high)
        self.volume_button.setIconSize(QSize(17, 17))
        self.volume_button.setFixedSize(30, 30)
        self.volume_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.volume_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.volume_button.setToolTip("静音")
        self.volume_button.setAccessibleName("静音")
        self.volume_button.clicked.connect(self.toggle_mute)

        self.volume_slider = VolumeSlider()
        self.volume_slider.setObjectName("volume")
        self.volume_slider.setRange(0, 150)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(78)
        self.volume_slider.valueChanged.connect(self._set_volume)

        self.volume_value_label = QLabel("100%")
        self.volume_value_label.setObjectName("volumeValue")
        self.volume_value_label.setFixedWidth(34)
        self.volume_value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.fullscreen_button = QPushButton()
        self.fullscreen_button.setObjectName("ghostIconButton")
        self.fullscreen_button.setIcon(self._icon_fs_enter)
        self.fullscreen_button.setIconSize(QSize(15, 15))
        self.fullscreen_button.setFixedSize(30, 30)
        self.fullscreen_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.fullscreen_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fullscreen_button.setToolTip("全屏 (双击画面 / F11)")
        self.fullscreen_button.setAccessibleName("全屏")
        self.fullscreen_button.clicked.connect(self._toggle_fullscreen)

        controls.addWidget(self.back_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.forward_button)
        controls.addWidget(self.stop_button)
        controls.addSpacing(2)
        controls.addWidget(_make_divider())
        controls.addSpacing(4)
        controls.addWidget(self.time_label)
        controls.addStretch(1)
        controls.addWidget(self.audio_button)
        controls.addWidget(self.subtitle_button)
        controls.addWidget(self.speed_toggle_button)
        controls.addSpacing(2)
        controls.addWidget(_make_divider())
        controls.addSpacing(2)
        controls.addWidget(self.volume_button)
        controls.addWidget(self.volume_slider)
        controls.addWidget(self.volume_value_label)
        controls.addWidget(self.fullscreen_button)
        deck_layout.addLayout(controls)

        # Collapsible Secondary Drawer (Speed & Audio Pitch)
        self.speed_drawer = QFrame()
        self.speed_drawer.setObjectName("speedDrawer")
        speed_controls = QHBoxLayout(self.speed_drawer)
        speed_controls.setContentsMargins(2, 10, 2, 2)
        speed_controls.setSpacing(6)

        self.speed_label = QLabel("倍速")
        self.speed_label.setObjectName("sectionLabel")

        stepper_pill = QFrame()
        stepper_pill.setObjectName("stepperPill")
        stepper_layout = QHBoxLayout(stepper_pill)
        stepper_layout.setContentsMargins(3, 2, 3, 2)
        stepper_layout.setSpacing(1)

        self.speed_down = QPushButton("−")
        self.speed_down.setObjectName("speedNudge")
        self.speed_down.setToolTip("降低播放速度")
        self.speed_down.setFixedSize(24, 24)
        self.speed_down.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_down.clicked.connect(lambda: self._step_speed(-1))

        self.speed_spin = WarmDoubleSpinBox()
        self.speed_spin.setObjectName("speed")
        self.speed_spin.setRange(0.25, 4.0)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setValue(1.0)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setFixedWidth(58)
        self.speed_spin.setKeyboardTracking(False)
        self.speed_spin.valueChanged.connect(self._set_speed)

        self.speed_up = QPushButton("+")
        self.speed_up.setObjectName("speedNudge")
        self.speed_up.setToolTip("提高播放速度")
        self.speed_up.setFixedSize(24, 24)
        self.speed_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_up.clicked.connect(lambda: self._step_speed(1))

        stepper_layout.addWidget(self.speed_down)
        stepper_layout.addWidget(self.speed_spin)
        stepper_layout.addWidget(self.speed_up)

        self.speed_reset = QPushButton("1x")
        self.speed_reset.setObjectName("speedReset")
        self.speed_reset.setToolTip("重置为正常速度")
        self.speed_reset.setFixedSize(34, 28)
        self.speed_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.speed_reset.clicked.connect(lambda: self._set_speed(1.0))

        self.speed_presets = WarmComboBox()
        self.speed_presets.setObjectName("compactCombo")
        self.speed_presets.setEditable(True)
        self.speed_presets.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.speed_presets.setMinimumWidth(94)
        self.speed_presets.setMaximumWidth(116)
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

        self.speed_step = WarmComboBox()
        self.speed_step.setObjectName("compactCombo")
        self.speed_step.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )
        self.speed_step.setMinimumWidth(104)
        self.speed_step.addItem("步进 0.10x", 0.1)
        self.speed_step.addItem("步进 0.25x", 0.25)

        self.pitch_enabled = WarmCheckBox("音高保持")
        self.pitch_enabled.setChecked(True)
        self.pitch_enabled.toggled.connect(self._apply_pitch_mode)

        self.pitch_mode = WarmComboBox()
        self.pitch_mode.setObjectName("compactCombo")
        self.pitch_mode.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )
        self.pitch_mode.setMinimumWidth(72)
        self.pitch_mode.addItem("流畅", "scaletempo2")
        self.pitch_mode.addItem("人声", "rubberband")
        self.pitch_mode.setToolTip("流畅：scaletempo2；人声清晰：Rubber Band")
        self.pitch_mode.currentIndexChanged.connect(
            lambda _index: self._apply_pitch_mode()
        )

        self.hold_speed = WarmComboBox()
        self.hold_speed.setObjectName("compactCombo")
        self.hold_speed.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )
        self.hold_speed.setMinimumWidth(90)
        self.hold_speed.setToolTip("按住视频区右方向键时临时使用")
        self.hold_speed.addItem("长按 2x", 2.0)
        self.hold_speed.addItem("长按 3x", 3.0)

        speed_controls.addWidget(self.speed_label)
        speed_controls.addWidget(stepper_pill)
        speed_controls.addWidget(self.speed_reset)
        speed_controls.addWidget(self.speed_presets)
        speed_controls.addWidget(self.speed_step)
        speed_controls.addStretch(1)
        speed_controls.addWidget(self.pitch_enabled)
        speed_controls.addWidget(self.pitch_mode)
        speed_controls.addWidget(self.hold_speed)
        self.speed_drawer.hide()
        deck_layout.addWidget(self.speed_drawer)

        self._root_layout.addWidget(self.control_deck)
        self.setCentralWidget(root)

    def _populate_settings_menu(self) -> None:
        wrapper = QWidget(self.settings_menu)
        wrapper_layout = QHBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(10, 6, 12, 6)
        wrapper_layout.addWidget(self.reduce_motion)
        motion_action = QWidgetAction(self.settings_menu)
        motion_action.setDefaultWidget(wrapper)
        self.settings_menu.addAction(motion_action)

        self.settings_menu.addSeparator()
        for hint in (
            "Space · 播放 / 暂停",
            "← / → · 快退 / 快进 5 秒",
            "长按 → · 临时倍速",
            "↑ / ↓ / 滚轮 · 音量",
            "双击 / F11 · 全屏",
            "Esc · 取消拖动 / 退出全屏",
        ):
            item = self.settings_menu.addAction(hint)
            item.setEnabled(False)

        self.settings_menu.addSeparator()
        self.settings_menu.addAction(
            "打开播放记录目录…", self._open_state_directory
        )

    def _open_state_directory(self) -> None:
        folder = self._state_path.parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            * {
                font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
                outline: none;
            }
            QWidget#root {
                background: #141413;
                color: #f2f0ea;
            }
            QLabel {
                color: #d9d5cd;
                font-size: 13px;
            }
            QLabel#brand {
                color: #f2f0ea;
                font-size: 13px;
                font-weight: 700;
                letter-spacing: 1.8px;
            }
            QLabel#brandSlash {
                color: #d97757;
                font-size: 14px;
                font-weight: 700;
                padding: 0 2px;
            }
            QLabel#fileLabel {
                color: #e6e2da;
                font-size: 13px;
                padding-left: 2px;
            }
            QLabel#fileLabel[state="idle"] {
                color: #827d75;
            }
            QLabel#fileLabel[state="error"] {
                color: #e58572;
            }
            QLabel#sectionLabel {
                color: #8c877e;
                font-size: 12px;
                font-weight: 500;
            }
            QLabel#timeLabel {
                color: #e4e0d8;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: 12.5px;
            }
            QLabel#timeLabel[previewing="true"] {
                color: #e38869;
            }
            QLabel#volumeValue {
                color: #8f8a82;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: 11.5px;
            }
            QLabel#volumeValue[boosted="true"] {
                color: #d97757;
            }

            QFrame#videoFrame {
                background: #0b0b0b;
                border: 1px solid #23221f;
                border-radius: 10px;
            }
            QFrame#videoFrame[fullscreen="true"] {
                border: 0;
                border-radius: 0;
            }
            QWidget#videoSurface {
                background: #0b0b0b;
            }

            QFrame#controlDeck {
                background: #1a1a19;
                border: 1px solid #272622;
                border-radius: 14px;
            }
            QFrame#controlDeck[fullscreen="true"] {
                border-radius: 0;
                border-left: 0;
                border-right: 0;
                border-bottom: 0;
            }
            QFrame#speedDrawer {
                border-top: 1px solid #252420;
                background: transparent;
            }
            QFrame#hairlineDivider {
                background: #2b2926;
                border: 0;
            }
            QFrame#stepperPill {
                background: #21201e;
                border: 1px solid #302e2a;
                border-radius: 8px;
            }

            QPushButton {
                background: #22211f;
                color: #e8e5de;
                border: 1px solid #302e2a;
                border-radius: 8px;
                padding: 5px 11px;
                font-size: 12.5px;
            }
            QPushButton:hover {
                background: #2b2926;
                border-color: #3f3c37;
            }
            QPushButton:pressed {
                background: #33312d;
            }
            QPushButton:focus {
                border-color: #5b9cf5;
            }

            QPushButton#openButton {
                background: #22211f;
                color: #f2f0ea;
                border: 1px solid #34322d;
                border-radius: 8px;
                padding: 5px 13px;
                font-weight: 500;
            }
            QPushButton#openButton:hover {
                background: #2c2a26;
                border-color: #47443d;
            }
            QPushButton#openButton:pressed {
                background: #34312d;
            }

            QPushButton#transportButton {
                background: #f2f0ea;
                color: #141413;
                border: 0;
                border-radius: 18px;
                padding: 0;
            }
            QPushButton#transportButton:hover {
                background: #ffffff;
            }
            QPushButton#transportButton:pressed {
                background: #dbd7ce;
            }
            QPushButton#transportButton:focus {
                border: 2px solid #5b9cf5;
            }
            QPushButton#transportButton:disabled {
                background: #3b3935;
            }

            QPushButton#ghostIconButton, QToolButton#ghostIconButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 0;
            }
            QPushButton#ghostIconButton:hover, QToolButton#ghostIconButton:hover {
                background: #262522;
                border-color: #312f2b;
            }
            QPushButton#ghostIconButton:pressed, QToolButton#ghostIconButton:pressed {
                background: #2f2d29;
            }
            QPushButton#ghostIconButton:focus, QToolButton#ghostIconButton:focus {
                border-color: #5b9cf5;
            }

            QToolButton#ghostPill {
                background: transparent;
                color: #cfc9be;
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 5px 6px;
                font-size: 12.5px;
            }
            QToolButton#ghostPill:hover {
                background: #252421;
                color: #f2f0ea;
                border-color: #302e2a;
            }
            QToolButton#ghostPill:pressed {
                background: #2e2c28;
            }
            QToolButton#ghostPill:focus {
                border-color: #5b9cf5;
            }
            QToolButton::menu-indicator {
                image: none;
                width: 0px;
            }

            QPushButton#speedToggle {
                background: #22211f;
                color: #d6d2c9;
                border: 1px solid #2e2c28;
                border-radius: 8px;
                padding: 4px 10px;
                min-height: 20px;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: 12px;
            }
            QPushButton#speedToggle:hover {
                background: #2a2926;
                border-color: #3e3b36;
                color: #f2f0ea;
            }
            QPushButton#speedToggle[accent="true"] {
                background: rgba(217, 119, 87, 0.16);
                color: #eb9a7f;
                border-color: rgba(217, 119, 87, 0.42);
            }
            QPushButton#speedToggle[accent="true"]:hover {
                background: rgba(217, 119, 87, 0.24);
                border-color: rgba(217, 119, 87, 0.58);
            }
            QPushButton#speedToggle:focus {
                border-color: #5b9cf5;
            }

            QPushButton#speedNudge {
                background: transparent;
                color: #d6d2c9;
                border: 0;
                border-radius: 6px;
                padding: 0;
                font-size: 14px;
                font-weight: 500;
            }
            QPushButton#speedNudge:hover {
                background: #2e2c28;
                color: #f2f0ea;
            }
            QPushButton#speedNudge:pressed {
                background: #383631;
            }

            QPushButton#speedReset {
                background: #21201e;
                color: #b4afa6;
                border: 1px solid #302e2a;
                border-radius: 7px;
                padding: 0;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: 12px;
            }
            QPushButton#speedReset:hover {
                background: #2b2926;
                color: #f2f0ea;
                border-color: #413e38;
            }
            QPushButton#speedReset[active="true"] {
                color: #eb9a7f;
                border-color: rgba(217, 119, 87, 0.40);
            }

            QDoubleSpinBox#speed {
                background: transparent;
                color: #f2f0ea;
                border: 0;
                padding: 2px 2px;
                font-family: "Cascadia Mono", Consolas, monospace;
                font-size: 12.5px;
                selection-background-color: #2a78d6;
                selection-color: #ffffff;
            }

            QComboBox {
                background: #21201e;
                color: #dfdacf;
                border: 1px solid #302e2a;
                border-radius: 7px;
                padding: 4px 20px 4px 8px;
                min-height: 20px;
                font-size: 12px;
            }
            QComboBox:hover {
                background: #292724;
                border-color: #3f3c36;
            }
            QComboBox:focus {
                border-color: #5b9cf5;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 22px;
                border: 0;
                background: transparent;
            }
            QComboBox::down-arrow {
                image: none;
                width: 0px;
                height: 0px;
            }
            QComboBox QAbstractItemView {
                background: #1e1d1b;
                color: #ebe8e1;
                border: 1px solid #34322d;
                border-radius: 8px;
                padding: 4px;
                selection-background-color: #2c2a26;
                selection-color: #f5f3ee;
            }

            QMenu {
                background: #1e1d1b;
                color: #ebe8e1;
                border: 1px solid #34322d;
                border-radius: 10px;
                padding: 5px;
            }
            QMenu::item {
                padding: 6px 26px 6px 12px;
                border-radius: 6px;
                font-size: 12.5px;
            }
            QMenu::item:selected {
                background: #2b2926;
                color: #f5f3ee;
            }
            QMenu::item:disabled {
                color: #7c776f;
                font-size: 11.5px;
            }
            QMenu::separator {
                height: 1px;
                background: #2c2a27;
                margin: 5px 8px;
            }

            QToolTip {
                background: #22211f;
                color: #f2f0ea;
                border: 1px solid #383530;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11.5px;
            }
            """
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._dwm_styled:
            self._dwm_styled = True
            apply_dark_titlebar(int(self.winId()))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh_file_label_elide()

    def _toggle_speed_drawer(self, expanded: bool) -> None:
        self.speed_drawer.setVisible(expanded)
        self.speed_toggle_button.setIcon(
            self._icon_chev_up if expanded else self._icon_chev_down
        )
        self._sync_speed_indicator()

    def _sync_speed_indicator(self) -> None:
        self.speed_toggle_button.setText(f"{self._speed:.2f}x ")
        non_unity = abs(self._speed - 1.0) > 0.005
        accent = non_unity or self.speed_toggle_button.isChecked()
        if self.speed_toggle_button.property("accent") != accent:
            self.speed_toggle_button.setProperty("accent", accent)
            self.speed_toggle_button.style().unpolish(self.speed_toggle_button)
            self.speed_toggle_button.style().polish(self.speed_toggle_button)
        if self.speed_reset.property("active") != non_unity:
            self.speed_reset.setProperty("active", non_unity)
            self.speed_reset.style().unpolish(self.speed_reset)
            self.speed_reset.style().polish(self.speed_reset)

    def _sync_volume_display(self) -> None:
        val = self.volume_slider.value()
        if self._muted or val == 0:
            self.volume_button.setIcon(self._icon_vol_mute)
            self.volume_button.setToolTip("取消静音")
            self.volume_value_label.setText("静音" if self._muted else "0%")
        elif val < 50:
            self.volume_button.setIcon(self._icon_vol_low)
            self.volume_button.setToolTip("静音")
            self.volume_value_label.setText(f"{val}%")
        else:
            self.volume_button.setIcon(self._icon_vol_high)
            self.volume_button.setToolTip("静音")
            self.volume_value_label.setText(f"{val}%")

        boosted = self._muted or val > 100
        if self.volume_value_label.property("boosted") != boosted:
            self.volume_value_label.setProperty("boosted", boosted)
            self.volume_value_label.style().unpolish(self.volume_value_label)
            self.volume_value_label.style().polish(self.volume_value_label)

    def _sync_play_button(self) -> None:
        show_play = self._paused or (not self._current_path and self._duration <= 0)
        if show_play:
            self.play_button.setIcon(self._icon_play)
            self.play_button.setToolTip("播放 (Space)")
            self.play_button.setAccessibleName("播放")
        else:
            self.play_button.setIcon(self._icon_pause)
            self.play_button.setToolTip("暂停 (Space)")
            self.play_button.setAccessibleName("暂停")

    def _set_file_status(self, text: str, *, state: str = "active") -> None:
        self._display_title = text
        self._is_error_status = state == "error"
        if self.file_label.property("state") != state:
            self.file_label.setProperty("state", state)
            self.file_label.style().unpolish(self.file_label)
            self.file_label.style().polish(self.file_label)
        self.file_label.setToolTip(text if state != "idle" else "")
        self._refresh_file_label_elide()
        if state == "active" and text:
            self.setWindowTitle(f"{text} — Eclipse Player")
        else:
            self.setWindowTitle("Eclipse Player")

    def _refresh_file_label_elide(self) -> None:
        if not self._display_title:
            return
        if self._is_error_status:
            self.file_label.setText(self._display_title)
            return
        avail = max(140, self.file_label.width() - 6)
        elided = self.file_label.fontMetrics().elidedText(
            self._display_title, Qt.TextElideMode.ElideMiddle, avail
        )
        self.file_label.setText(elided)

    def _sync_playlist_badge(self) -> None:
        count = len(self._playlist)
        if count > 1:
            self.playlist_button.setText(f"{self._playlist_index + 1} / {count}")
            self.playlist_button.show()
        else:
            self.playlist_button.hide()

    def _rebuild_playlist_menu(self) -> None:
        self.playlist_menu.clear()
        if len(self._playlist) <= 1:
            empty = self.playlist_menu.addAction("播放列表仅 1 项")
            empty.setEnabled(False)
            return
        prev_action = self.playlist_menu.addAction("上一个", lambda: self._jump_playlist(self._playlist_index - 1))
        prev_action.setEnabled(self._playlist_index > 0)
        next_action = self.playlist_menu.addAction("下一个", lambda: self._jump_playlist(self._playlist_index + 1))
        next_action.setEnabled(self._playlist_index + 1 < len(self._playlist))
        self.playlist_menu.addSeparator()
        group = QActionGroup(self.playlist_menu)
        group.setExclusive(True)
        for index, item in enumerate(self._playlist):
            name = Path(item).name
            label = f"{index + 1}. {name}"
            if len(label) > 56:
                label = label[:53] + "…"
            action = QAction(label, self.playlist_menu)
            action.setCheckable(True)
            action.setChecked(index == self._playlist_index)
            group.addAction(action)
            action.triggered.connect(
                lambda _checked=False, idx=index: self._jump_playlist(idx)
            )
            self.playlist_menu.addAction(action)

    def _jump_playlist(self, index: int) -> None:
        if not self._backend or not (0 <= index < len(self._playlist)):
            return
        try:
            self._playlist_index = index
            self._backend.command("set", "playlist-pos", str(index))
            self._set_file_status(Path(self._playlist[index]).name, state="active")
            self._sync_playlist_badge()
        except Exception as exc:
            self._show_error(str(exc))

    def _install_shortcuts(self) -> None:
        bindings = (
            (Qt.Key.Key_Space, self.toggle_pause),
            (Qt.Key.Key_Left, lambda: self._seek_relative(-5)),
            (Qt.Key.Key_Right, lambda: self._seek_relative(5)),
            (
                Qt.Key.Key_Up,
                lambda: self.volume_slider.setValue(
                    min(150, self.volume_slider.value() + 5)
                ),
            ),
            (
                Qt.Key.Key_Down,
                lambda: self.volume_slider.setValue(
                    max(0, self.volume_slider.value() - 5)
                ),
            ),
            (Qt.Key.Key_F11, self._toggle_fullscreen),
            (Qt.Key.Key_Escape, self._handle_escape),
        )
        self._shortcuts: list[QShortcut] = []
        for key, callback in bindings:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    def _handle_escape(self) -> None:
        if self._seeking:
            self._cancel_seek(restore_position=True, resume_initial=True)
            return
        if self.isFullScreen():
            self._toggle_fullscreen()

    def _start_backend(self) -> None:
        library = resolve_libmpv_path()
        try:
            self._backend = MpvBackend(library, int(self.video.winId()))
        except Exception as exc:
            self._set_file_status(
                f"Playback engine unavailable: {exc}", state="error"
            )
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
        result["subtitle_delay"] = number("subtitle_delay", 0.0, -10.0, 10.0)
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
            self.volume_slider.setValue(max(0, min(150, int(state["volume"]))))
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
            self.pitch_mode.setCurrentIndex(self.pitch_mode.findData(pitch_mode))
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
            self._set_file_status(
                Path(files[self._playlist_index]).name, state="active"
            )
            self._sync_playlist_badge()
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
            self._apply_fullscreen_chrome(False)
        else:
            self.showFullScreen()
            self._apply_fullscreen_chrome(True)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._apply_fullscreen_chrome(self.isFullScreen())

    def _apply_fullscreen_chrome(self, is_fullscreen: bool) -> None:
        if getattr(self, "_fullscreen_chrome", None) == is_fullscreen:
            return
        self._fullscreen_chrome = is_fullscreen
        self.header_widget.setVisible(not is_fullscreen)
        if is_fullscreen:
            self._root_layout.setContentsMargins(0, 0, 0, 0)
            self._root_layout.setSpacing(0)
            self._video_frame_layout.setContentsMargins(0, 0, 0, 0)
            if self.speed_toggle_button.isChecked():
                self.speed_toggle_button.setChecked(False)
        else:
            self._root_layout.setContentsMargins(16, 10, 16, 14)
            self._root_layout.setSpacing(10)
            self._video_frame_layout.setContentsMargins(1, 1, 1, 1)
        self.video_frame.setProperty("fullscreen", is_fullscreen)
        self.video_frame.style().unpolish(self.video_frame)
        self.video_frame.style().polish(self.video_frame)
        self.control_deck.setProperty("fullscreen", is_fullscreen)
        self.control_deck.style().unpolish(self.control_deck)
        self.control_deck.style().polish(self.control_deck)
        self.fullscreen_button.setIcon(
            self._icon_fs_exit if is_fullscreen else self._icon_fs_enter
        )
        self.fullscreen_button.setToolTip(
            "退出全屏 (Esc / 双击)" if is_fullscreen else "全屏 (双击画面 / F11)"
        )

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
        self._sync_speed_indicator()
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
        start_dir = (
            str(Path(self._current_path).parent)
            if self._current_path and Path(self._current_path).exists()
            else str(Path.home())
        )
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "打开媒体",
            start_dir,
            "媒体文件 (*.mp4 *.mkv *.avi *.mov *.flv *.webm *.ts *.m4v *.wmv *.rmvb *.mpg *.mpeg *.mp3 *.flac *.wav *.m4a *.ogg *.opus);;所有文件 (*)",
        )
        if paths:
            self.open_paths(paths)

    def open_paths(self, paths: list[str]) -> None:
        files = [str(Path(path).resolve()) for path in paths if Path(path).is_file()]
        if not files:
            folders = [Path(path) for path in paths if Path(path).is_dir()]
            if folders:
                media_exts = {
                    ".mp4", ".mkv", ".avi", ".mov", ".flv", ".webm", ".ts",
                    ".m4v", ".wmv", ".rmvb", ".mpg", ".mpeg",
                    ".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus",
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
        delay.addAction(
            "重置延迟", lambda: self._adjust_subtitle_delay(-self._subtitle_delay)
        )

    @staticmethod
    def _track_label(track: dict, fallback: str) -> str:
        title = str(
            track.get("title")
            or track.get("lang")
            or f"{fallback} {track.get('id', '')}"
        )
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
        start_dir = (
            str(Path(self._current_path).parent)
            if self._current_path and Path(self._current_path).exists()
            else str(Path.home())
        )
        path, _ = QFileDialog.getOpenFileName(
            self,
            "加载外挂字幕",
            start_dir,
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
            self._sync_play_button()
        elif name == "volume" and isinstance(value, (float, int)):
            self._volume = float(value)
            self.volume_slider.blockSignals(True)
            self.volume_slider.setValue(round(self._volume))
            self.volume_slider.blockSignals(False)
            self._sync_volume_display()
        elif name == "speed" and isinstance(value, (float, int)):
            self._speed = float(value)
            self.speed_spin.blockSignals(True)
            self.speed_spin.setValue(self._speed)
            self.speed_spin.blockSignals(False)
            self._sync_speed_indicator()
        elif name == "mute" and isinstance(value, bool):
            self._muted = value
            self._sync_volume_display()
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
                self._sync_playlist_badge()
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
                self._set_file_status(Path(value).name, state="active")
                self._sync_playlist_badge()
        elif name == "file-loaded":
            self._paused = False
            self._sync_play_button()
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
        if self.time_label.property("previewing") != self._seeking:
            self.time_label.setProperty("previewing", self._seeking)
            self.time_label.style().unpolish(self.time_label)
            self.time_label.style().polish(self.time_label)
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

    def _format_hover_time(self, ratio: float) -> str:
        if self._duration <= 0:
            return ""
        return self._format_time(max(0.0, min(self._duration, ratio * self._duration)))

    @staticmethod
    def _format_time(seconds: float) -> str:
        value = max(0, int(seconds))
        hours, remainder = divmod(value, 3600)
        minutes, secs = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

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
                self._sync_play_button()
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
                    self._sync_play_button()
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
                    self._sync_play_button()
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
                self._sync_play_button()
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
            self._current_path = ""
            self.seek.setValue(0)
            self.time_label.setText("00:00 / 00:00")
            self._paused = True
            self._sync_play_button()
            self._set_file_status("拖入视频文件，或点击打开", state="idle")
        except Exception as exc:
            self._show_error(str(exc))

    def toggle_mute(self) -> None:
        if self._backend:
            try:
                self._backend.command("cycle", "mute")
            except Exception as exc:
                self._show_error(str(exc))

    def _set_volume(self, value: int) -> None:
        self._sync_volume_display()
        if self._backend:
            try:
                self._backend.command("set", "volume", str(value))
            except Exception as exc:
                self._show_error(str(exc))

    def _show_error(self, message: str) -> None:
        logger.warning("%s", message)
        self._set_file_status(message, state="error")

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
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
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
