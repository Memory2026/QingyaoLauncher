"""r9.4 音乐播放器 + 真实音频电平。

用 ``QtMultimedia`` 的 ``QMediaPlayer`` 放歌，用 ``QAudioBufferOutput`` 拿解码后的
PCM 帧，算 RMS 当作「当前有多响」，再推给背景做起伏——**不是随机抖动，也不是
假动画**，是真实波形包络。

降级路径（都会如实告诉界面，不假装在播）：
- 环境没有 ``QtMultimedia`` → ``available = (False, "这个环境没有 QtMultimedia")``
- 没有音频输出设备（云主机常见）→ 打开文件成功但 ``play()`` 报错，界面写原因
- 拿不到 ``QAudioBufferOutput`` → 能放歌，但 ``reactive = False``，背景不动
"""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QBuffer, QByteArray, QObject, QTimer, Signal

try:  # QtMultimedia 在部分无 GUI 依赖的机器上缺失
    from PySide6.QtMultimedia import (
        QAudioBufferOutput, QAudioFormat, QAudioInput, QAudioOutput, QAudioSink,
        QMediaDevices, QMediaPlayer,
    )
    _MM_IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001
    QMediaPlayer = None  # type: ignore[assignment]
    QAudioOutput = None  # type: ignore[assignment]
    QAudioBufferOutput = None  # type: ignore[assignment]
    QAudioInput = None  # type: ignore[assignment]
    QAudioFormat = None  # type: ignore[assignment]
    QMediaDevices = None  # type: ignore[assignment]
    QAudioSink = None  # type: ignore[assignment]
    _MM_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

AUDIO_SUFFIXES = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus")


def _rms_of_buffer(buffer) -> float:
    """从 QAudioBuffer 里取一帧的 RMS，归一化到 0..1。取不到就返回 0。"""
    try:
        fmt = buffer.format()
        n = buffer.frameCount()
        if n <= 0:
            return 0.0
        channels = max(1, fmt.channelCount())
        sample_fmt = fmt.sampleFormat()
        total = 0.0
        count = 0
        if sample_fmt == fmt.SampleFormat.UInt8:
            raw = bytes(buffer.constData())
            for i in range(0, min(len(raw), n * channels)):
                v = (raw[i] - 128) / 128.0
                total += v * v
                count += 1
        elif sample_fmt == fmt.SampleFormat.Int16:
            data = buffer.data() if hasattr(buffer, "data") else None
            raw = bytes(data) if data is not None else b""
            if not raw:
                return 0.0
            import array
            arr = array.array("h")
            arr.frombytes(raw[: (len(raw) // 2) * 2])
            for v in arr[::channels]:
                f = v / 32768.0
                total += f * f
                count += 1
        elif sample_fmt == fmt.SampleFormat.Int32:
            import array
            data = buffer.data() if hasattr(buffer, "data") else None
            raw = bytes(data) if data is not None else b""
            if not raw:
                return 0.0
            arr = array.array("i")
            arr.frombytes(raw[: (len(raw) // 4) * 4])
            for v in arr[::channels]:
                f = v / 2147483648.0
                total += f * f
                count += 1
        elif sample_fmt == fmt.SampleFormat.Float:
            import array
            data = buffer.data() if hasattr(buffer, "data") else None
            raw = bytes(data) if data is not None else b""
            if not raw:
                return 0.0
            arr = array.array("f")
            arr.frombytes(raw[: (len(raw) // 4) * 4])
            for v in arr[::channels]:
                total += float(v) * float(v)
                count += 1
        if not count:
            return 0.0
        return min(1.0, math.sqrt(total / count) * 2.2)  # 2.2 是听感增益，不是随机值
    except Exception:  # noqa: BLE001 - 单帧算不出来就当作静音
        return 0.0


class MusicEngine(QObject):
    """一个够用的本地音乐播放器：选文件、播放/暂停/停止、音量、循环、电平。"""

    level_changed = Signal(float)      # 0..1 平滑后的响度
    state_changed = Signal(str)        # playing / paused / stopped / error
    message = Signal(str)              # 给人看的一句话（出错原因等）
    finished = Signal()                # 一首自然放完（用来接下一首，用户主动停止不发）

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._level = 0.0
        self._target = 0.0
        self._path = ""
        self._volume = 40
        self._state = "stopped"
        self.reactive = False
        self._player = None
        self._output = None
        self._buffer_out = None
        self._user_stopped = False
        self._device_name = ""
        self._reactive_wanted = True

        self.available, self.reason = self._probe()

        # 平滑定时器：把 target 缓动到 level，避免背景一跳一跳
        self._smooth = QTimer(self)
        self._smooth.setInterval(33)   # ~30fps
        self._smooth.timeout.connect(self._tick)

    # ---------------- 能力探测 ----------------
    @staticmethod
    def _probe() -> tuple[bool, str]:
        if QMediaPlayer is None:
            return False, f"这个环境没有 QtMultimedia（{_MM_IMPORT_ERROR}）"
        try:
            out = QAudioOutput()
            out.setVolume(0.4)
            desc = out.device().description() if hasattr(out, "device") else ""
            return True, f"音频输出：{desc or '系统默认设备'}"
        except Exception as exc:  # noqa: BLE001
            return False, f"音频输出不可用：{type(exc).__name__}: {exc}"

    def _ensure_player(self) -> bool:
        if self._player is not None or not self.available:
            return self._player is not None
        try:
            self._output = QAudioOutput(self)
            self._output.setVolume(self._volume / 100.0)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._output)
            self._player.setLoops(QMediaPlayer.Loops.Infinite)
            self._player.playbackStateChanged.connect(self._on_state)
            self._player.errorOccurred.connect(self._on_error)
            if QAudioBufferOutput is not None and getattr(self, "_reactive_wanted", True):
                try:
                    self._buffer_out = QAudioBufferOutput(self)
                    self._buffer_out.audioBufferReceived.connect(self._on_buffer)
                    self._player.setAudioBufferOutput(self._buffer_out)
                    self.reactive = True
                except Exception:  # noqa: BLE001
                    self.reactive = False
            return True
        except Exception as exc:  # noqa: BLE001
            self.available = False
            self.reason = f"播放器初始化失败：{type(exc).__name__}: {exc}"
            return False

    # ---------------- 对外接口 ----------------
    @property
    def path(self) -> str:
        return self._path

    @property
    def state(self) -> str:
        return self._state

    def set_file(self, path: str) -> bool:
        """设置音源；返回是否可放（文件不存在 / 无解码器都如实返回 False）。

        r9.8.1：除了本机文件，也接受 http(s) 直链——网络音源（模组那种做法）拿到
        的 mp3 直链由内置播放器自己解码出声，不必再开别的听歌软件。
        """
        path = str(path or "")
        self._path = path
        if not path:
            self.stop()
            return False
        is_url = path.lower().startswith(("http://", "https://"))
        if not is_url and not os.path.exists(path):
            self.message.emit(f"音频文件不存在：{path}")
            return False
        if not self._ensure_player():
            return False
        try:
            from PySide6.QtCore import QUrl

            self._player.setSource(QUrl(path) if is_url else QUrl.fromLocalFile(path))
            return True
        except Exception as exc:  # noqa: BLE001
            self.message.emit(f"加载音频失败：{type(exc).__name__}: {exc}")
            return False

    # ---------------- r9.13：输出设备 / 自检 / 律动旁路 ----------------
    #: 名字里带这些词的，都是「录进来」的设备，不能当音响用
    INPUT_WORDS = ("麦克风", "microphone", "mic ", "mic(", "line in", "输入",
                   "立体声混音", "stereo mix", "loopback", "wave out mix")

    #: 名字里带这些词的，是「虚拟声卡」：声音会被远程/转发软件吃掉，本机扬声器听不到。
    #: 典型：ToDesk / 向日葵 / VB-Audio Cable / Voicemeeter / BlackHole / OBS 虚拟设备
    VIRTUAL_WORDS = ("virtual", "虚拟", "todesk", "to desk", "sunlogin", "向日葵",
                     "vb-audio", "vb audio", "voicemeeter", "cable input", "cable output",
                     "blackhole", "soundflower", "nvidia broadcast", "obs ", "obs-",
                     "steam streaming", "remote audio", "dante", "reastream", "vac ")

    @classmethod
    def looks_like_virtual(cls, name: str) -> bool:
        low = (name or "").lower()
        return any(word in low for word in cls.VIRTUAL_WORDS)

    @classmethod
    def looks_like_input(cls, name: str) -> bool:
        low = (name or "").lower()
        return any(word in low for word in cls.INPUT_WORDS)

    def outputs(self) -> list:
        """系统里的**放音**设备：[(显示名, 是否默认)]。

        只取 QMediaDevices.audioOutputs()，并且额外把名字像麦克风/线路输入的滤掉 ——
        个别机器的驱动会把输入设备也报成 output，选它必然没声音。
        """
        if QMediaDevices is None:
            return []
        try:
            default = QMediaDevices.defaultAudioOutput()
            default_id = default.id() if default is not None else b""
            default_virtual = self.looks_like_virtual(
                (default.description() or default.name()) if default is not None else "")
            physical, virtuals = [], []
            for dev in QMediaDevices.audioOutputs():
                name = dev.description() or dev.name() or "未命名设备"
                if self.looks_like_input(name):
                    continue          # 麦克风之类不算放音设备
                is_virtual = self.looks_like_virtual(name)
                row = (name, (dev.id() == default_id) and not is_virtual, is_virtual)
                (virtuals if is_virtual else physical).append(row)
            rows = physical + virtuals      # 真实音箱/耳机永远排在前面
            if default_virtual and rows and not any(r[1] for r in rows):
                rows[0] = (rows[0][0], True, rows[0][2])   # 默认是虚拟的，就把第一个物理设备当默认
            return rows
        except Exception:  # noqa: BLE001
            return []

    def default_physical(self) -> str:
        """挑一个真能出声的设备：默认优先，默认是虚拟声卡就取第一个物理设备。"""
        rows = self.outputs()
        for name, is_default, _v in rows:
            if is_default:
                return name
        for name, _d, is_virtual in rows:
            if not is_virtual:
                return name
        return ""

    def current_device(self) -> str:
        return getattr(self, "_device_name", "") or ""

    def set_output_device(self, name: str) -> bool:
        """手动指定输出设备（按显示名匹配）。没找到返回 False。"""
        if QMediaDevices is None or QAudioOutput is None:
            return False
        try:
            if self.looks_like_input(name):
                return False          # 麦克风/线路输入不能当输出
            target = None
            for dev in QMediaDevices.audioOutputs():
                if (dev.description() or dev.name()) == name:
                    target = dev
                    break
            if target is None:
                return False
            self._device_name = name
            if self._player is None:
                self._ensure_player()
            if self._output is not None:
                self._output.setDevice(target)
            return True
        except Exception:  # noqa: BLE001
            return False

    def set_reactive(self, on: bool) -> None:
        """关掉「波形律动」= 不挂 QAudioBufferOutput（个别机器上它能影响出声）。"""
        self._reactive_wanted = bool(on)
        if self._player is None:
            return
        try:
            if on and self._buffer_out is None and QAudioBufferOutput is not None:
                self._buffer_out = QAudioBufferOutput(self)
                self._buffer_out.audioBufferReceived.connect(self._on_buffer)
                self._player.setAudioBufferOutput(self._buffer_out)
                self.reactive = True
            elif not on and self._buffer_out is not None:
                self._player.setAudioBufferOutput(None)
                self._buffer_out = None
                self.reactive = False
        except Exception:  # noqa: BLE001
            pass

    def selftest(self) -> tuple[bool, str]:
        """音频自检：列设备 + 直接用 QAudioSink 放 0.6 秒测试音，回报真实状态。"""
        if QMediaDevices is None or QAudioSink is None:
            return False, f"没有 QtMultimedia，无法自检（{_MM_IMPORT_ERROR}）"
        lines = []
        cur = self.current_device()
        if cur:
            if self.looks_like_virtual(cur):
                lines.append(f"⚠ 你现在选中「{cur}」——这是虚拟声卡，"
                             f"声音会被远程/转发软件吃掉，本机扬声器听不到。请改选不带「虚拟」的那个。")
            else:
                lines.append(f"当前选中：{cur}")
        try:
            default = QMediaDevices.defaultAudioOutput()
            lines.append(f"默认输出：{default.description() if default else '（没有默认设备）'}")
            outs = self.outputs()
            lines.append(f"放音设备共 {len(outs)} 个（这里才是出声音的，麦克风不会出现在这）：")
            for name, is_default, is_virtual in outs:
                tag = "（虚拟声卡·本机听不到）" if is_virtual else ""
                lines.append(f"  {'*' if is_default else ' '} {name}{tag}")
            try:
                ins = [d.description() or d.name() for d in QMediaDevices.audioInputs()]
            except Exception:  # noqa: BLE001
                ins = []
            if ins:
                lines.append(f"（另有 {len(ins)} 个录音设备，如麦克风/立体声混音，不能当音响用）")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"列设备失败：{type(exc).__name__}: {exc}")
        # 直接用 QAudioSink 放一段 440Hz 正弦，绕开 QMediaPlayer
        try:
            fmt = QAudioFormat()
            fmt.setSampleRate(44100)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            want = cur if (cur and not self.looks_like_virtual(cur)) else self.default_physical()
            device = None
            for dev in QMediaDevices.audioOutputs():
                if (dev.description() or dev.name()) == want:
                    device = dev
                    break
            if device is not None:
                lines.append(f"测试音走的是：{want}")
            sink = QAudioSink(device, fmt, self) if device is not None else QAudioSink(fmt, self)
            data = QByteArray()
            frames = int(44100 * 0.6)
            for i in range(frames):
                value = int(12000 * math.sin(2 * math.pi * 440 * i / 44100))
                data.append(bytes([(value >> 8) & 0xFF, value & 0xFF]))
            buf = QBuffer(self)
            buf.setData(data)
            buf.open(QBuffer.OpenModeFlag.ReadOnly)
            sink.start(buf)          # 播放中（0.6 秒）
            self._test_sink = sink   # 保引用，别被 GC
            self._test_buffer = buf
            lines.append(f"测试音：已向声卡推了 {frames} 帧 440Hz 正弦（0.6 秒）")
            lines.append(f"QAudioSink 状态：{sink.state()}  错误：{sink.error()}")
            lines.append("如果你听到了『嘟——』一声，说明声卡和路由是通的，"
                         "问题在播放器那一路；如果没听到，是设备或系统静音的问题。")
            return True, "\n".join(lines)
        except Exception as exc:  # noqa: BLE001
            lines.append(f"测试音失败：{type(exc).__name__}: {exc}")
            return False, "\n".join(lines)

    def set_volume(self, percent: int) -> None:
        self._volume = max(0, min(100, int(percent)))
        if self._output is not None:
            try:
                self._output.setVolume(self._volume / 100.0)
            except Exception:  # noqa: BLE001
                pass

    def _hook_end(self) -> None:
        """挂一次「放完了」监听（QMediaPlayer 只会自然停在 EndOfMedia）。"""
        if self._player is None or getattr(self, "_end_hooked", False):
            return
        try:
            self._player.mediaStatusChanged.connect(self._on_media_status)
            self._end_hooked = True
        except Exception:  # noqa: BLE001
            pass

    def _on_media_status(self, status) -> None:
        try:
            if status != QMediaPlayer.MediaStatus.EndOfMedia:
                return
        except Exception:  # noqa: BLE001
            return
        if self._user_stopped:
            return
        self._smooth.stop()
        self._target = 0.0
        self.finished.emit()

    def play(self) -> bool:
        self._user_stopped = False
        if not self._path or not self._ensure_player():
            self.message.emit(self.reason or "还没选音频文件")
            return False
        self._hook_end()
        try:
            self._player.play()
            self._smooth.start()
            return True
        except Exception as exc:  # noqa: BLE001
            self.message.emit(f"播放失败：{type(exc).__name__}: {exc}")
            return False

    def pause(self) -> None:
        if self._player is not None:
            try:
                self._player.pause()
            except Exception:  # noqa: BLE001
                pass
        self._smooth.stop()
        self._target = 0.0

    def stop(self) -> None:
        self._user_stopped = True
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:  # noqa: BLE001
                pass
        self._smooth.stop()
        self._target = 0.0
        self._level = 0.0
        self.level_changed.emit(0.0)
        self._state = "stopped"

    def toggle(self) -> None:
        if self._state == "playing":
            self.pause()
        else:
            self.play()

    # ---------------- 内部 ----------------
    def _on_buffer(self, buffer) -> None:
        self._target = _rms_of_buffer(buffer)

    def _on_state(self, state) -> None:
        try:
            name = {QMediaPlayer.PlaybackState.PlayingState: "playing",
                    QMediaPlayer.PlaybackState.PausedState: "paused",
                    QMediaPlayer.PlaybackState.StoppedState: "stopped"}.get(state, "stopped")
        except Exception:  # noqa: BLE001
            name = "stopped"
        self._state = name
        self.state_changed.emit(name)

    def _on_error(self, *_args) -> None:
        err = ""
        try:
            err = self._player.errorString() if self._player is not None else ""
        except Exception:  # noqa: BLE001
            err = ""
        self.message.emit(f"播放出错：{err or '未知原因（可能是没有音频输出设备）'}")
        self._target = 0.0

    def _tick(self) -> None:
        # 一阶低通：起得快、落得慢，听起来才像跟着节拍呼吸
        target = self._target
        rate = 0.55 if target > self._level else 0.16
        self._level += (target - self._level) * rate
        if self._level < 0.002:
            self._level = 0.0
        self.level_changed.emit(self._level)


# ---------------------------------------------------------------- 系统声音律动


#: 这些名字的输入设备通常是「系统正在放的声音」（Windows 立体声混音 / 虚拟声卡）
SYSTEM_MIX_HINTS = ("stereo mix", "立体声混音", "what u hear", "loopback", "cable output",
                    "混音", "monitor of")


class SystemAudioMonitor(QObject):
    """抓「系统正在放的声音」算电平——用来让背景/按钮跟着汽水、华为音乐一起动。

    原理：Windows 的声音设置里启用「立体声混音」（Stereo Mix）后，它会作为输入设备出现，
    内容是当前所有程序正在播放的混音。我们用 ``QAudioInput`` 读它，算 RMS 得到电平。

    为什么不做「从平台拉音频流」：汽水 / 华为音乐的歌是加密流，抓不到文件也不允许转发，
    唯一在 Windows 上稳定可行的办法就是这条系统级别的「听设备输出」。

    云主机这类没有输入设备的环境会返回 ``available = False`` 并写清原因，不假装在动。
    """

    level_changed = Signal(float)
    message = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._input = None
        self._io = None
        self._device = None
        self._level = 0.0
        self._target = 0.0
        self._smooth = QTimer(self)
        self._smooth.setInterval(33)
        self._smooth.timeout.connect(self._tick)
        self.available, self.reason = self._probe()
        self.reactive = self.available

    # ---------------- 能力探测 ----------------
    @staticmethod
    def devices() -> list[str]:
        """当前系统里可选的录音/混音设备名。"""
        if QMediaDevices is None:
            return []
        try:
            return [d.description() for d in QMediaDevices.audioInputs()]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _pick_default():
        if QMediaDevices is None:
            return None
        try:
            candidates = list(QMediaDevices.audioInputs())
        except Exception:  # noqa: BLE001
            return None
        if not candidates:
            return None
        for device in candidates:
            name = (device.description() or "").lower()
            if any(hint.lower() in name for hint in SYSTEM_MIX_HINTS):
                return device
        return QMediaDevices.defaultAudioInput()

    @staticmethod
    def _probe() -> tuple[bool, str]:
        if QAudioInput is None:
            return False, "这个环境没有 QtMultimedia 的录音接口。"
        device = SystemAudioMonitor._pick_default()
        if device is None or getattr(device, "isNull", lambda: True)():
            return False, ("没找到可用的录音/混音设备。想让画面跟着汽水/华为音乐动，"
                           "请在 Windows 声音设置 → 录制 里启用「立体声混音」。")
        return True, f"跟随系统声音：{device.description()}"

    # ---------------- 起停 ----------------
    def device_names(self) -> list[str]:
        return self.devices()

    def start(self, device_name: str = "") -> bool:
        """开始监听系统声音。``device_name`` 留空就用探测到的混音设备。"""
        if QAudioInput is None:
            self.message.emit("这个环境没有录音接口，没法跟随系统声音。")
            return False
        device = None
        try:
            for candidate in QMediaDevices.audioInputs():
                if not device_name or candidate.description() == device_name:
                    device = candidate
                    break
        except Exception:  # noqa: BLE001
            device = None
        if device is None:
            device = self._pick_default()
        if device is None:
            self.message.emit(self.reason)
            return False
        try:
            fmt = QAudioFormat()
            fmt.setSampleRate(44100)
            fmt.setChannelCount(2)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self._input = QAudioInput(device, self)
            self._io = self._input.start()
            if self._io is None:
                self.message.emit("系统声音监听起不来（设备被占用？）。")
                return False
            self._io.readyRead.connect(self._on_ready)
            self._device = device.description()
            self.available = True
            self.reactive = True
            self._smooth.start()
            self.message.emit(f"正在跟随系统声音：{self._device}")
            return True
        except Exception as exc:  # noqa: BLE001
            self.available = False
            self.reason = f"系统声音监听失败：{type(exc).__name__}: {exc}"
            self.message.emit(self.reason)
            return False

    def stop(self) -> None:
        self._smooth.stop()
        try:
            if self._input is not None:
                self._input.stop()
        except Exception:  # noqa: BLE001
            pass
        self._input = None
        self._io = None
        self._target = 0.0
        self._level = 0.0
        self.level_changed.emit(0.0)

    def is_running(self) -> bool:
        return self._io is not None

    # ---------------- 内部 ----------------
    def _on_ready(self) -> None:
        if self._io is None:
            return
        try:
            data = bytes(self._io.readAll())
        except Exception:  # noqa: BLE001
            return
        # Int16 立体声：两字节一个采样、两个采样一帧
        if len(data) < 4:
            return
        total = 0
        count = 0
        for i in range(0, len(data) - 3, 4):
            left = int.from_bytes(data[i:i + 2], "little", signed=True)
            right = int.from_bytes(data[i + 2:i + 4], "little", signed=True)
            sample = (left + right) / 2.0 / 32768.0
            total += sample * sample
            count += 1
        if count:
            self._target = min(1.0, (total / count) ** 0.5 * 3.2)

    def _tick(self) -> None:
        rate = 0.55 if self._target > self._level else 0.16
        self._level += (self._target - self._level) * rate
        if self._level < 0.002:
            self._level = 0.0
        self.level_changed.emit(self._level)
