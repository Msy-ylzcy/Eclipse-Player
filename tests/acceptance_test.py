from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg.exe was not found on PATH.")
    return path


def run_ffmpeg(*args: str) -> None:
    result = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if result.returncode:
        raise RuntimeError(
            f"FFmpeg failed: {' '.join(args)}\n{result.stderr[-4000:]}"
        )


def make_assets(directory: Path) -> tuple[list[Path], Path]:
    h264 = directory / "h264.mp4"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=24:duration=3",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=3",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(h264),
    )

    hevc = directory / "hevc-4k.mkv"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=green:s=3840x2160:r=12:d=1.5",
        "-c:v",
        "libx265",
        "-preset",
        "ultrafast",
        "-x265-params",
        "pools=1:frame-threads=1:log-level=error",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(hevc),
    )

    vp9 = directory / "vp9.webm"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=24:duration=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=550:sample_rate=48000:duration=2",
        "-c:v",
        "libvpx-vp9",
        "-deadline",
        "realtime",
        "-cpu-used",
        "8",
        "-threads",
        "2",
        "-c:a",
        "libopus",
        "-shortest",
        str(vp9),
    )

    flv = directory / "legacy.flv"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=24:duration=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=660:sample_rate=44100:duration=2",
        "-c:v",
        "flv",
        "-q:v",
        "10",
        "-c:a",
        "libmp3lame",
        "-shortest",
        str(flv),
    )

    transport = directory / "transport.ts"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=24:duration=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=770:sample_rate=48000:duration=2",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-f",
        "mpegts",
        "-shortest",
        str(transport),
    )

    ass = directory / "styled.ass"
    ass.write_text(
        """[Script Info]
ScriptType: v4.00+
PlayResX: 640
PlayResY: 360
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Arial,30,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,0,2,18,18,28,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
Dialogue: 0,0:00:00.40,0:00:02.70,Default,,0,0,0,,ASS STYLE ACCEPTANCE
""",
        encoding="utf-8",
    )
    tracks = directory / "tracks-ass.mkv"
    run_ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=24:duration=3",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=3",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=660:sample_rate=48000:duration=3",
        "-i",
        str(ass),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-map",
        "2:a:0",
        "-map",
        "3:s:0",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-metadata:s:a:0",
        "title=English",
        "-metadata:s:a:0",
        "language=eng",
        "-metadata:s:a:1",
        "title=Commentary",
        "-metadata:s:a:1",
        "language=jpn",
        "-c:s",
        "ass",
        "-shortest",
        str(tracks),
    )
    return [h264, hevc, vp9, flv, transport, tracks], tracks


def write_marker(path: Path, values: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values), encoding="utf-8")
    temporary.replace(path)


def benchmark_worker(media: Path, marker: Path, state_path: Path) -> int:
    started = time.perf_counter()
    data: dict = {"milestones": {"process_entry": started}, "console_window": None}

    def mark(name: str) -> None:
        data["milestones"][name] = time.perf_counter()
        write_marker(marker, data)

    try:
        import ctypes
        from PySide6.QtCore import QPoint, QTimer
        from PySide6.QtWidgets import QApplication

        from app.main_window import MainWindow

        os.environ["ECLIPSE_PLAYER_STATE_PATH"] = str(state_path)

        class BenchmarkWindow(MainWindow):
            def _start_backend(self) -> None:
                QTimer.singleShot(40, self._start_measured_backend)

            def _start_measured_backend(self) -> None:
                mark("libmpv_load_started")
                super()._start_backend()
                if not self._backend:
                    raise RuntimeError(self.file_label.text())
                mark("libmpv_ready")
                self._backend.signals.event.connect(self._on_benchmark_event)
                mark("video_load_started")
                self.open_paths([str(media)])

            def _on_benchmark_event(self, name: str, _value: object) -> None:
                if name == "file-loaded" and not getattr(self, "_frame_polling", False):
                    self._frame_polling = True
                    QTimer.singleShot(80, self._check_first_frame)

            def _check_first_frame(self) -> None:
                try:
                    app = QApplication.instance()
                    screen = app.primaryScreen() if app else None
                    if not screen:
                        raise RuntimeError("No active screen for visible-frame capture.")
                    point = self.video.mapToGlobal(QPoint(0, 0))
                    image = screen.grabWindow(
                        0,
                        point.x(),
                        point.y(),
                        self.video.width(),
                        self.video.height(),
                    ).toImage()
                    colors: set[int] = set()
                    visible = 0
                    for y in range(0, image.height(), max(1, image.height() // 24)):
                        for x in range(0, image.width(), max(1, image.width() // 32)):
                            color = image.pixelColor(x, y)
                            rgb = (color.red(), color.green(), color.blue())
                            colors.add((rgb[0] << 16) | (rgb[1] << 8) | rgb[2])
                            if max(rgb) > 48:
                                visible += 1
                    if len(colors) >= 12 and visible >= 12:
                        mark("first_visible_frame")
                        data["frame_capture"] = {
                            "width": image.width(),
                            "height": image.height(),
                            "sampled_colors": len(colors),
                            "visible_samples": visible,
                        }
                        write_marker(marker, data)
                        self.close()
                        QTimer.singleShot(80, app.quit)
                        return
                    QTimer.singleShot(100, self._check_first_frame)
                except Exception as exc:
                    data["error"] = str(exc)
                    write_marker(marker, data)
                    app = QApplication.instance()
                    self.close()
                    QTimer.singleShot(80, app.quit)

        app = QApplication([str(ROOT / "main.py")])
        app.setApplicationName("Eclipse Acceptance Benchmark")
        app.setStyle("Fusion")
        window = BenchmarkWindow([])
        window.resize(1000, 660)
        window.show()
        QTimer.singleShot(0, lambda: mark("window_interactive"))
        QTimer.singleShot(30_000, app.quit)
        data["console_window"] = bool(ctypes.windll.kernel32.GetConsoleWindow())
        write_marker(marker, data)
        code = app.exec()
        data["exit_code"] = code
        write_marker(marker, data)
        if data.get("error"):
            return 1
        return 0 if "first_visible_frame" in data["milestones"] else 2
    except Exception:
        data["error"] = traceback.format_exc()
        write_marker(marker, data)
        return 1


class RuntimeMatrix:
    def __init__(self, app, window, media: list[Path], tracks_file: Path) -> None:
        from PySide6.QtCore import QTimer

        self.QTimer = QTimer
        self.app = app
        self.window = window
        self.backend = window._backend
        self.media = media
        self.tracks_file = tracks_file
        self.index = 0
        self.rows: list[dict] = []
        self.seek_results: list[dict] = []
        self.filter_results: list[dict] = []
        self.error: str | None = None
        self._loading = False
        if self.backend:
            self.backend.signals.event.connect(self._event)

    def start(self) -> None:
        if not self.backend:
            self.fail("libmpv failed to initialize.")
            return
        self.load_next()

    def _event(self, name: str, _value: object) -> None:
        if name == "file-loaded" and self._loading:
            self._loading = False
            self.QTimer.singleShot(500, self.capture_current)

    def load_next(self) -> None:
        if self.index >= len(self.media):
            self.run_filter_matrix()
            return
        self._loading = True
        self.window.open_paths([str(self.media[self.index])])
        self.QTimer.singleShot(20_000, self._load_timeout)

    def _load_timeout(self) -> None:
        if self._loading:
            self.fail(f"Timed out loading {self.media[self.index].name}.")

    def prop(self, name: str) -> str | None:
        return self.backend.get_property_string(name)

    def capture_current(self) -> None:
        path = self.media[self.index]
        duration = self.prop("duration")
        row = {
            "file": path.name,
            "container": self.prop("current-demuxer"),
            "video_codec": self.prop("video-codec"),
            "audio_codec": self.prop("audio-codec"),
            "duration": duration,
            "hwdec_current": self.prop("hwdec-current"),
            "frame_drop_count": self.prop("frame-drop-count"),
            "vo_delayed_frame_count": self.prop("vo-delayed-frame-count"),
            "audio_params": self.prop("audio-params"),
            "audio_tracks": len(self.window._audio_tracks),
            "subtitle_tracks": len(self.window._subtitle_tracks),
        }
        if not row["video_codec"] or not duration:
            self.fail(f"Missing decoded video properties for {path.name}: {row}")
            return
        self.rows.append(row)
        if path.name == "h264.mp4":
            self.run_seek_burst()
            return
        self.index += 1
        self.load_next()

    def run_seek_burst(self) -> None:
        self.backend.command("set", "pause", "yes")
        targets = [0.35, 1.05, 1.8]
        self._seek_targets = iter(targets)
        self._seek_next()

    def _seek_next(self) -> None:
        target = next(self._seek_targets, None)
        if target is None:
            self.backend.command("set", "pause", "no")
            self.index += 1
            self.load_next()
            return
        started = time.perf_counter()
        self.backend.command("seek", f"{target:.3f}", "absolute+exact")
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.seek_results.append(
            {"target_seconds": target, "command_ms": round(elapsed_ms, 3)}
        )
        self._seek_started = started
        self._seek_target = target
        self.QTimer.singleShot(30, self._poll_seek)

    def _poll_seek(self) -> None:
        position = self.prop("time-pos")
        try:
            reached = position is not None and abs(float(position) - self._seek_target) < 0.08
        except ValueError:
            reached = False
        if reached:
            self.seek_results[-1]["property_response_ms"] = round(
                (time.perf_counter() - self._seek_started) * 1000, 3
            )
            self._seek_next()
            return
        if time.perf_counter() - self._seek_started > 2.0:
            self.seek_results[-1]["property_response_ms"] = None
            self.seek_results[-1]["observed_time_pos"] = position
            self._seek_next()
            return
        self.QTimer.singleShot(30, self._poll_seek)

    def run_filter_matrix(self) -> None:
        if not self.window._audio_tracks:
            self.fail("Dual-audio MKV did not expose audio tracks.")
            return
        if not self.window._subtitle_tracks:
            self.fail("ASS MKV did not expose a subtitle track.")
            return
        track_codecs = [
            str(track.get("codec", "")).lower()
            for track in self.window._subtitle_tracks
        ]
        if not any("ass" in codec or "ssa" in codec for codec in track_codecs):
            self.fail(f"ASS subtitle codec was not exposed: {track_codecs}")
            return
        self.window._select_track("aid", int(self.window._audio_tracks[0]["id"]))
        self.backend.command("set", "pause", "yes")
        self.backend.command("seek", "0.8", "absolute+exact")
        self.backend.command("set", "sid", "no")
        self.QTimer.singleShot(150, self._capture_ass_without_subtitle)

    def _screen_video_image(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication

        screen = QApplication.instance().primaryScreen()
        if not screen:
            raise RuntimeError("No active screen for ASS rendering comparison.")
        point = self.window.video.mapToGlobal(QPoint(0, 0))
        return screen.grabWindow(
            0,
            point.x(),
            point.y(),
            self.window.video.width(),
            self.window.video.height(),
        ).toImage()

    @staticmethod
    def _subtitle_region_pixels(image) -> list[int]:
        x_step = max(1, image.width() // 320)
        y_step = max(1, image.height() // 200)
        return [
            image.pixel(x, y)
            for y in range(0, image.height(), y_step)
            for x in range(0, image.width(), x_step)
        ]

    def _capture_ass_without_subtitle(self) -> None:
        try:
            self._ass_before = self._subtitle_region_pixels(
                self._screen_video_image()
            )
            self.window._select_track(
                "sid", int(self.window._subtitle_tracks[0]["id"])
            )
            self.QTimer.singleShot(180, self._capture_ass_with_subtitle)
        except Exception as exc:
            self.fail(f"ASS baseline screenshot failed: {exc}")

    def _capture_ass_with_subtitle(self) -> None:
        try:
            image = self._screen_video_image()
            after = self._subtitle_region_pixels(image)
            text = self.prop("sub-text") or ""
            changed = sum(
                first != second
                for first, second in zip(self._ass_before, after)
            )
            if "ASS STYLE ACCEPTANCE" not in text:
                self.fail(f"ASS subtitle text was not active: {text!r}")
                return
            if changed < 30:
                self.fail(
                    "ASS text was present but the captured video pixels did not change "
                    f"enough to confirm visible rendering (changed={changed})."
                )
                return
            self.ass_render = {
                "sub_text": text,
                "changed_pixels_in_video_region": changed,
                "capture_size": [image.width(), image.height()],
            }
            self.backend.command("set", "pause", "no")
            self._filter_cases = [
                (speed, mode, enabled)
                for speed in (0.5, 1.0, 2.0, 3.0)
                for mode, enabled in (
                    ("scaletempo2", True),
                    ("rubberband", True),
                    ("scaletempo2", False),
                )
            ]
            self._filter_next()
        except Exception as exc:
            self.fail(f"ASS visible-render verification failed: {exc}")

    def _filter_next(self) -> None:
        if not self._filter_cases:
            self.window._set_speed(1.0)
            self.window.pitch_mode.setCurrentIndex(0)
            self.window.pitch_enabled.setChecked(True)
            self.window._apply_pitch_mode()
            self.finish()
            return
        speed, mode, enabled = self._filter_cases.pop(0)
        self.window.pitch_mode.setCurrentIndex(
            self.window.pitch_mode.findData(mode)
        )
        self.backend.command("set", "pause", "yes")
        self.backend.command("seek", "0", "absolute+exact")
        self.window.pitch_enabled.setChecked(enabled)
        self.window._set_speed(speed)
        self.window._apply_pitch_mode()
        self.backend.command("set", "pause", "no")
        before = self.prop("time-pos")
        self.QTimer.singleShot(
            220,
            lambda: self._capture_filter(speed, mode, enabled, before),
        )

    def _capture_filter(
        self, speed: float, mode: str, enabled: bool, before: str | None
    ) -> None:
        after = self.prop("time-pos")
        filter_chain = self.prop("af") or ""
        pitch_correction = self.prop("audio-pitch-correction")
        audio_params = self.prop("audio-params")
        try:
            advanced = (
                before is not None
                and after is not None
                and float(after) > float(before) + 0.015
            )
        except ValueError:
            advanced = False
        row = {
            "speed": speed,
            "mode": mode if enabled else "off",
            "pitch_correction": pitch_correction,
            "audio_filter": filter_chain,
            "audio_params": audio_params,
            "time_pos_advanced": advanced,
        }
        self.filter_results.append(row)
        if enabled and mode == "rubberband" and "rubberband" not in filter_chain.lower():
            self.fail(f"Rubber Band was selected but not active: {row}")
            return
        if not enabled and pitch_correction not in ("no", "false", "0"):
            self.fail(f"Pitch correction did not turn off: {row}")
            return
        if not audio_params:
            self.fail(f"No active audio parameters in filter test: {row}")
            return
        self._filter_next()

    def fail(self, message: str) -> None:
        if self.error:
            return
        self.error = message
        self.finish()

    def finish(self) -> None:
        if self.backend:
            try:
                self.backend.command("set", "pause", "yes")
            except Exception:
                pass
        self.window.close()
        self.app.quit()


def run_benchmarks(media: Path, temp: Path) -> list[dict]:
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        raise RuntimeError(f"pythonw.exe not found beside {sys.executable}.")
    rows = []
    for index in range(5):
        marker = temp / f"bench-{index + 1}.json"
        state = temp / f"bench-state-{index + 1}.json"
        command = [
            str(pythonw),
            str(Path(__file__).resolve()),
            "--bench-worker",
            str(media),
            str(marker),
            str(state),
        ]
        launch = time.perf_counter()
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=os.environ.copy(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            exit_code = process.wait(timeout=40)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=5)
            raise RuntimeError(f"pythonw benchmark process {process.pid} timed out.")
        if process.poll() is None:
            raise RuntimeError(f"pythonw benchmark process {process.pid} remained alive.")
        if not marker.exists():
            raise RuntimeError(f"pythonw process produced no result (exit {exit_code}).")
        data = json.loads(marker.read_text(encoding="utf-8"))
        if exit_code != 0 or data.get("error"):
            raise RuntimeError(
                f"pythonw benchmark {index + 1} failed: "
                f"exit={exit_code}, data={data}"
            )
        marks = data["milestones"]
        rows.append(
            {
                "run": index + 1,
                "cache": "fresh process; OS file cache uncontrolled"
                if index == 0
                else "fresh process; media/runtime likely warm in OS cache",
                "window_interactive_ms": round(
                    (marks["window_interactive"] - launch) * 1000, 3
                ),
                "libmpv_ready_ms": round((marks["libmpv_ready"] - launch) * 1000, 3),
                "load_to_visible_frame_ms": round(
                    (
                        marks["first_visible_frame"]
                        - marks["video_load_started"]
                    )
                    * 1000,
                    3,
                ),
                "console_window_present": data["console_window"],
                "exit_code": exit_code,
                "frame_capture": data.get("frame_capture"),
            }
        )
    return rows


def summary(rows: list[dict], key: str) -> dict:
    values = sorted(float(row[key]) for row in rows)
    middle = values[len(values) // 2]
    if len(values) % 2 == 0:
        middle = (values[len(values) // 2 - 1] + middle) / 2
    return {
        "min_ms": round(values[0], 3),
        "median_ms": round(middle, 3),
        "max_ms": round(values[-1], 3),
    }


def run_runtime_matrix(media: list[Path], tracks_file: Path, temp: Path) -> dict:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from app.main_window import MainWindow

    os.environ["ECLIPSE_PLAYER_STATE_PATH"] = str(temp / "matrix-state.json")
    os.environ["ECLIPSE_MPV_LOG_PATH"] = str(temp / "mpv-runtime.log")
    app = QApplication([str(ROOT / "main.py")])
    app.setApplicationName("Eclipse Acceptance Matrix")
    app.setStyle("Fusion")
    window = MainWindow([])
    window.resize(1120, 720)
    window.show()
    result: dict = {}

    def start() -> None:
        runner = RuntimeMatrix(app, window, media, tracks_file)
        result["runner"] = runner
        QTimer.singleShot(0, runner.start)

    QTimer.singleShot(200, start)
    QTimer.singleShot(120_000, app.quit)
    app.exec()
    runner = result.get("runner")
    if runner is None:
        raise RuntimeError("Runtime matrix did not start.")
    if runner.error:
        raise RuntimeError(runner.error)
    log_path = temp / "mpv-runtime.log"
    logs = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    return {
        "formats": runner.rows,
        "rapid_seek": runner.seek_results,
        "audio_filters": runner.filter_results,
            "ass_render": getattr(runner, "ass_render", None),
        "mpv_log_keywords": {
            "scaletempo2": "scaletempo2" in logs.lower(),
            "rubberband": "rubberband" in logs.lower(),
            "d3d11va": "d3d11va" in logs.lower(),
        },
    }


def run_parent() -> int:
    if os.name != "nt":
        raise RuntimeError("Acceptance tests require the Windows native renderer.")
    with tempfile.TemporaryDirectory(prefix="eclipse-acceptance-") as temporary:
        temp = Path(temporary)
        media, tracks_file = make_assets(temp)
        benchmarks = run_benchmarks(media[0], temp)
        matrix = run_runtime_matrix(media, tracks_file, temp)
        output = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "python": sys.version,
            "pythonw": str(Path(sys.executable).with_name("pythonw.exe")),
            "ffmpeg": subprocess.run(
                [ffmpeg_path(), "-version"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout.splitlines()[0],
            "benchmark_condition": (
                "5 fresh pythonw processes. Run 1 is process-cold; Windows file "
                "cache is not flushed. Runs 2-5 reuse warmed media and runtime files."
            ),
            "benchmarks": benchmarks,
            "benchmark_summary": {
                key: summary(benchmarks, key)
                for key in (
                    "window_interactive_ms",
                    "libmpv_ready_ms",
                    "load_to_visible_frame_ms",
                )
            },
            "matrix": matrix,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--bench-worker":
        raise SystemExit(
            benchmark_worker(
                Path(sys.argv[2]),
                Path(sys.argv[3]),
                Path(sys.argv[4]),
            )
        )
    raise SystemExit(run_parent())
