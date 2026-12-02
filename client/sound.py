"""Синтез и воспроизведение музыки меню/боя и звуковых эффектов через QtMultimedia."""

from __future__ import annotations

import hashlib
import io
import math
import os
import random
import struct
import sys
import tempfile
import wave
from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtWidgets import QApplication

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer, QSoundEffect
except ImportError:  # pragma: no cover
    QAudioOutput = None  # type: ignore[assignment,misc]
    QMediaDevices = None  # type: ignore[assignment,misc]
    QMediaPlayer = None  # type: ignore[assignment,misc]
    QSoundEffect = None  # type: ignore[assignment,misc]

try:
    import winsound
except ImportError:  # pragma: no cover
    winsound = None  # type: ignore[assignment]


SAMPLE_RATE = 22050
AUDIO_CACHE_VERSION = "v2"


def _build_wav(samples: list[float]) -> bytes:
    """Преобразует список float [-1..1] в PCM 16-bit mono WAV."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        # Быстрая упаковка массива в bytes
        int_samples = [
            int(max(-1.0, min(1.0, s)) * 32767) for s in samples
        ]
        pcm = struct.pack(f"<{len(int_samples)}h", *int_samples)
        wf.writeframes(pcm)
    return buf.getvalue()


def _tone(
    freq: float,
    duration: float,
    volume: float = 0.25,
    decay: float = 4.0,
    attack: float = 0.008,
    harmonic: float = 0.25,
) -> list[float]:
    count = int(SAMPLE_RATE * duration)
    out: list[float] = [0.0] * count
    two_pi_f = 2.0 * math.pi * freq
    att_samples = max(1, int(SAMPLE_RATE * attack))
    inv_dur = 1.0 / max(duration, 0.01)
    for i in range(count):
        t = i / SAMPLE_RATE
        env = math.exp(-decay * t * inv_dur)
        if i < att_samples:
            env *= i / att_samples
        sig = math.sin(two_pi_f * t) + harmonic * math.sin(2.0 * two_pi_f * t)
        out[i] = sig * env * volume
    return out


def _sweep(
    start_freq: float,
    end_freq: float,
    duration: float,
    volume: float = 0.25,
    decay: float = 5.0,
) -> list[float]:
    count = int(SAMPLE_RATE * duration)
    out: list[float] = [0.0] * count
    phase = 0.0
    for i in range(count):
        progress = i / max(1, count - 1)
        freq = start_freq + (end_freq - start_freq) * progress
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-decay * progress)
        if i < 60:
            env *= i / 60.0
        out[i] = math.sin(phase) * env * volume
    return out


def _splash(duration: float = 0.28, volume: float = 0.28) -> list[float]:
    rng = random.Random(101)
    count = int(SAMPLE_RATE * duration)
    out: list[float] = [0.0] * count
    prev = 0.0
    bubble_phase = 0.0
    for i in range(count):
        progress = i / max(1, count - 1)
        env = math.exp(-5.5 * progress)
        if i < 80:
            env *= i / 80.0
        white = rng.uniform(-1.0, 1.0)
        prev = 0.72 * prev + 0.28 * white
        # Лёгкий пузырьковый бульк на спаде
        bubble_freq = 480.0 - 260.0 * progress
        bubble_phase += 2.0 * math.pi * bubble_freq / SAMPLE_RATE
        bubble = math.sin(bubble_phase) * 0.22 * math.exp(-8.0 * progress)
        out[i] = (prev * 0.85 + bubble) * env * volume
    return out


def _boom(
    start_freq: float,
    end_freq: float,
    duration: float,
    volume: float = 0.40,
    noise_level: float = 0.35,
) -> list[float]:
    rng = random.Random(7)
    count = int(SAMPLE_RATE * duration)
    out: list[float] = [0.0] * count
    phase = 0.0
    prev_noise = 0.0
    for i in range(count):
        progress = i / max(1, count - 1)
        freq = start_freq + (end_freq - start_freq) * progress
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-4.2 * progress)
        if i < 40:
            env *= i / 40.0
        raw_n = rng.uniform(-1.0, 1.0)
        prev_noise = 0.65 * prev_noise + 0.35 * raw_n
        noise = prev_noise * noise_level * math.exp(-6.5 * progress)
        out[i] = (math.sin(phase) * 0.78 + noise) * env * volume
    return out


def _mix_into(dst: list[float], src: list[float], start_idx: int) -> None:
    limit = min(len(dst), start_idx + len(src))
    for i in range(max(0, start_idx), limit):
        dst[i] += src[i - start_idx]


def _fade_loop_edges(samples: list[float], fade_samples: int = 440) -> None:
    """Мягко сглаживает начало и конец трека для бесшовного зацикливания."""
    n = len(samples)
    k = min(fade_samples, n // 4)
    for i in range(k):
        w = i / k
        samples[i] *= w
        samples[n - 1 - i] *= w


def _synth_menu_music() -> list[float]:
    """Спокойная морская эмбиент-мелодия для меню и расстановки (~16 сек, бесшовный цикл)."""
    beat = 0.75  # 80 BPM
    bar = beat * 4  # 3.0 сек
    bars = 4
    total_dur = bar * bars  # 12.0 сек
    total_samples = int(SAMPLE_RATE * total_dur)
    mix = [0.0] * total_samples

    # Мягкий шум прибоя на фоне с медленной волной
    rng = random.Random(303)
    surf_prev = 0.0
    two_pi = 2.0 * math.pi
    for i in range(total_samples):
        t = i / SAMPLE_RATE
        swell = 0.5 + 0.5 * math.sin(two_pi * (t / 6.0))
        surf_prev = 0.94 * surf_prev + 0.06 * rng.uniform(-1.0, 1.0)
        mix[i] += surf_prev * (0.04 + 0.05 * swell)

    # Тёплые аккорды пэда (Dm - Bb - F - C)
    chords = [
        (146.83, 220.00, 261.63, 349.23),  # Dm7
        (116.54, 174.61, 220.00, 293.66),  # Bbmaj7
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (130.81, 196.00, 246.94, 293.66),  # C/G add9
    ]
    bar_samples = int(SAMPLE_RATE * bar)
    for b_idx, chord in enumerate(chords):
        start = b_idx * bar_samples
        for freq in chord:
            pad = _tone(freq, bar * 0.98, volume=0.055, decay=1.3, attack=0.35, harmonic=0.12)
            _mix_into(mix, pad, start)

    # Мягкий арпеджио-перебор (морская арфа/челеста)
    arp_notes = [
        # Такт 1 (Dm)
        293.66, 349.23, 440.00, 523.25, 440.00, 349.23, 392.00, 440.00,
        # Такт 2 (Bb)
        233.08, 293.66, 349.23, 440.00, 349.23, 293.66, 329.63, 349.23,
        # Такт 3 (F)
        261.63, 349.23, 440.00, 523.25, 587.33, 523.25, 440.00, 349.23,
        # Такт 4 (C)
        261.63, 329.63, 392.00, 493.88, 392.00, 329.63, 293.66, 329.63,
    ]
    step = total_samples // len(arp_notes)
    for idx, freq in enumerate(arp_notes):
        pluck = _tone(freq, 0.72, volume=0.095, decay=5.2, attack=0.012, harmonic=0.22)
        _mix_into(mix, pluck, idx * step)

    _fade_loop_edges(mix)
    return mix


def _synth_battle_music() -> list[float]:
    """Напряжённая тактическая музыка для морского боя (~12.8 сек, 120 BPM)."""
    eighth = 0.25  # 120 BPM, восьмая нота
    steps_per_bar = 8
    bars = 6
    total_steps = steps_per_bar * bars  # 48 восьмых = 12.0 сек
    total_dur = total_steps * eighth
    total_samples = int(SAMPLE_RATE * total_dur)
    mix = [0.0] * total_samples

    # Пульсирующая басовая линия (E2 -> C2 -> D2 -> B1/E2)
    bass_roots = [
        82.41, 82.41, 82.41, 98.00, 82.41, 82.41, 110.00, 98.00,
        65.41, 65.41, 65.41, 82.41, 65.41, 65.41, 98.00, 82.41,
        73.42, 73.42, 73.42, 87.31, 73.42, 73.42, 98.00, 87.31,
        61.74, 61.74, 73.42, 82.41, 98.00, 82.41, 73.42, 61.74,
        82.41, 82.41, 98.00, 110.00, 82.41, 82.41, 123.47, 110.00,
        73.42, 73.42, 82.41, 98.00, 61.74, 61.74, 73.42, 77.78,
    ]

    # Тактический мотив верхнего регистра
    lead_pattern: dict[int, float] = {
        0: 329.63, 2: 392.00, 4: 440.00, 6: 493.88,
        8: 392.00, 10: 329.63, 12: 293.66, 14: 329.63,
        16: 349.23, 18: 440.00, 20: 493.88, 22: 523.25,
        24: 493.88, 26: 440.00, 28: 392.00, 30: 329.63,
        32: 329.63, 34: 493.88, 36: 440.00, 38: 392.00,
        40: 349.23, 42: 329.63, 44: 293.66, 46: 246.94,
    }

    step_samples = int(SAMPLE_RATE * eighth)
    kick = _boom(135.0, 45.0, 0.14, volume=0.19, noise_level=0.05)
    tick = _splash(0.05, volume=0.065)

    for s in range(total_steps):
        pos = s * step_samples
        bass_note = _tone(
            bass_roots[s], 0.23, volume=0.14, decay=4.5, attack=0.006, harmonic=0.35
        )
        _mix_into(mix, bass_note, pos)

        # Перкуссия: бочка на сильные доли, тик на слабые
        if s % 4 == 0:
            _mix_into(mix, kick, pos)
        elif s % 2 == 1:
            _mix_into(mix, tick, pos)

        if s in lead_pattern:
            lead = _tone(
                lead_pattern[s], 0.42, volume=0.095, decay=4.8, attack=0.01, harmonic=0.28
            )
            _mix_into(mix, lead, pos)

    _fade_loop_edges(mix)
    return mix


def _build_sfx_map() -> dict[str, bytes]:
    """Генерирует все звуковые эффекты игры."""
    win_seq = (
        _tone(523.25, 0.11, 0.22, 3.2)
        + _tone(659.25, 0.11, 0.22, 3.2)
        + _tone(783.99, 0.12, 0.24, 3.0)
        + _tone(1046.50, 0.30, 0.28, 2.4)
    )
    lose_seq = (
        _tone(392.00, 0.14, 0.20, 3.0)
        + _tone(349.23, 0.14, 0.20, 3.0)
        + _tone(311.13, 0.16, 0.22, 2.8)
        + _tone(261.63, 0.32, 0.24, 2.2)
    )
    sunk_mix = _boom(250.0, 48.0, 0.42, volume=0.42, noise_level=0.45)
    _mix_into(sunk_mix, _splash(0.30, volume=0.22), int(SAMPLE_RATE * 0.12))

    turn_seq = _tone(659.25, 0.08, 0.14, 5.0) + _tone(880.00, 0.14, 0.16, 4.5)

    return {
        "click": _build_wav(_tone(680.0, 0.045, volume=0.14, decay=7.0, attack=0.002)),
        "rotate": _build_wav(_sweep(420.0, 660.0, 0.075, volume=0.16, decay=5.5)),
        "place": _build_wav(_boom(320.0, 140.0, 0.09, volume=0.24, noise_level=0.12)),
        "remove": _build_wav(_sweep(520.0, 280.0, 0.08, volume=0.18, decay=5.0)),
        "fire": _build_wav(_sweep(760.0, 240.0, 0.12, volume=0.22, decay=4.5)),
        "miss": _build_wav(_splash(0.26, volume=0.28)),
        "hit": _build_wav(_boom(240.0, 68.0, 0.24, volume=0.38, noise_level=0.38)),
        "sunk": _build_wav(sunk_mix),
        "win": _build_wav(win_seq),
        "lose": _build_wav(lose_seq),
        "chat": _build_wav(_tone(987.77, 0.10, volume=0.14, decay=5.5, harmonic=0.1)),
        "turn": _build_wav(turn_seq),
    }


def _ensure_audio_files() -> tuple[dict[str, Path], dict[str, Path]]:
    """Сохраняет WAV-ресурсы в кэш-папку для QMediaPlayer и QSoundEffect."""
    cache_tag = hashlib.sha1(AUDIO_CACHE_VERSION.encode("utf-8")).hexdigest()[:8]
    base_dir = Path(tempfile.gettempdir()) / f"morskoy_boy_audio_{cache_tag}"
    base_dir.mkdir(parents=True, exist_ok=True)

    sfx_paths: dict[str, Path] = {}
    sfx_data: dict[str, bytes] | None = None
    sfx_names = (
        "click",
        "rotate",
        "place",
        "remove",
        "fire",
        "miss",
        "hit",
        "sunk",
        "win",
        "lose",
        "chat",
        "turn",
    )
    for name in sfx_names:
        path = base_dir / f"sfx_{name}.wav"
        if not path.exists() or path.stat().st_size == 0:
            if sfx_data is None:
                sfx_data = _build_sfx_map()
            path.write_bytes(sfx_data[name])
        sfx_paths[name] = path

    music_paths: dict[str, Path] = {}
    for track_name, synth_fn in (("menu", _synth_menu_music), ("battle", _synth_battle_music)):
        path = base_dir / f"music_{track_name}.wav"
        if not path.exists() or path.stat().st_size == 0:
            path.write_bytes(_build_wav(synth_fn()))
        music_paths[track_name] = path

    return sfx_paths, music_paths


class SoundManager(QObject):
    """Управляет фоновой музыкой (меню/бой), звуковыми эффектами и громкостью."""

    def __init__(
        self,
        enabled: bool = True,
        sfx_volume: float = 0.8,
        music_enabled: bool = True,
        music_volume: float = 0.45,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._sfx_enabled = enabled
        self._sfx_volume = max(0.0, min(1.0, sfx_volume))
        self._music_enabled = music_enabled
        self._music_volume = max(0.0, min(1.0, music_volume))
        self._current_track: str | None = None

        self._sfx_paths, self._music_paths = _ensure_audio_files()
        self._custom_music: dict[str, Path] = {}
        self._effects: dict[str, list[object]] = {}
        self._effect_cursor: dict[str, int] = {}
        self._player = None
        self._audio_output = None

        self._init_qt_audio()

    @staticmethod
    def _app_base_dir() -> Path:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
        return Path(__file__).resolve().parent.parent

    @staticmethod
    def _bundled_music_dir() -> Path:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass) / "client" / "assets" / "music"
        return Path(__file__).resolve().parent / "assets" / "music"

    def _resolve_music_path(self, track: str) -> Path | None:
        custom = self._custom_music.get(track)
        if custom is not None and custom.is_file():
            return custom
        for folder in (self._app_base_dir() / "music", self._bundled_music_dir()):
            if folder.is_dir():
                for ext in ("mp3", "wav", "ogg", "flac", "m4a"):
                    candidate = folder / f"{track}.{ext}"
                    if candidate.is_file():
                        return candidate
        return self._music_paths.get(track)

    def set_custom_music(self, track: str, file_path: str) -> None:
        """Задаёт пользовательский аудиофайл для трека ('menu' или 'battle') или сбрасывает на встроенный."""
        if track not in self._music_paths:
            return
        cleaned = file_path.strip()
        if cleaned and Path(cleaned).is_file():
            self._custom_music[track] = Path(cleaned)
        else:
            self._custom_music.pop(track, None)
        if self._current_track == track and self._music_enabled:
            self._start_track_playback(track, force=True)

    @property
    def enabled(self) -> bool:
        return self._sfx_enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self.set_sfx_enabled(value)

    @property
    def sfx_enabled(self) -> bool:
        return self._sfx_enabled

    @property
    def sfx_volume(self) -> float:
        return self._sfx_volume

    @property
    def music_enabled(self) -> bool:
        return self._music_enabled

    @property
    def music_volume(self) -> float:
        return self._music_volume

    @property
    def current_track(self) -> str | None:
        return self._current_track

    def _has_audio_device(self) -> bool:
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return False
        if QApplication.instance() is None or QMediaDevices is None:
            return False
        try:
            return len(QMediaDevices.audioOutputs()) > 0
        except Exception:
            return False

    def _init_qt_audio(self) -> None:
        if not self._has_audio_device():
            return
        if QMediaPlayer is not None and QAudioOutput is not None:
            try:
                self._audio_output = QAudioOutput(self)
                self._audio_output.setVolume(self._music_volume)
                self._player = QMediaPlayer(self)
                self._player.setAudioOutput(self._audio_output)
                self._player.setLoops(QMediaPlayer.Loops.Infinite)
            except Exception:
                self._player = None
                self._audio_output = None

        if QSoundEffect is not None:
            for name, path in self._sfx_paths.items():
                try:
                    # Небольшой пул на 2 экземпляра для одновременных/быстрых эффектов
                    pool = []
                    for _ in range(2):
                        eff = QSoundEffect(self)
                        eff.setSource(QUrl.fromLocalFile(str(path)))
                        eff.setVolume(self._sfx_volume)
                        pool.append(eff)
                    self._effects[name] = pool
                    self._effect_cursor[name] = 0
                except Exception:
                    continue

    def set_sfx_enabled(self, enabled: bool) -> None:
        self._sfx_enabled = bool(enabled)

    def set_sfx_volume(self, volume: float) -> None:
        self._sfx_volume = max(0.0, min(1.0, float(volume)))
        for pool in self._effects.values():
            for eff in pool:
                try:
                    eff.setVolume(self._sfx_volume)  # type: ignore[attr-defined]
                except Exception:
                    pass

    def set_music_enabled(self, enabled: bool) -> None:
        self._music_enabled = bool(enabled)
        if self._player is None:
            return
        if not self._music_enabled:
            self._player.pause()
        elif self._current_track is not None:
            self._start_track_playback(self._current_track, force=False)

    def set_music_volume(self, volume: float) -> None:
        self._music_volume = max(0.0, min(1.0, float(volume)))
        if self._audio_output is not None:
            self._audio_output.setVolume(self._music_volume)

    def play_music(self, track: str) -> None:
        """Запускает фоновую музыку ('menu' или 'battle') с зацикливанием."""
        if track not in self._music_paths:
            return
        changed = track != self._current_track
        self._current_track = track
        if not self._music_enabled:
            if self._player is not None:
                self._player.pause()
            return
        self._start_track_playback(track, force=changed)

    def _start_track_playback(self, track: str, *, force: bool) -> None:
        if self._player is None:
            return
        path = self._resolve_music_path(track)
        if path is None:
            return
        if force or self._player.source().isEmpty():
            self._player.setSource(QUrl.fromLocalFile(str(path)))
        if self._audio_output is not None:
            self._audio_output.setVolume(self._music_volume)
        self._player.play()

    def stop_music(self) -> None:
        """Останавливает воспроизведение музыки."""
        self._current_track = None
        if self._player is not None:
            self._player.stop()

    def play(self, name: str) -> None:
        """Асинхронно проигрывает звуковой эффект по имени."""
        if not self._sfx_enabled or self._sfx_volume <= 0.0:
            return
        pool = self._effects.get(name)
        if pool:
            idx = self._effect_cursor.get(name, 0) % len(pool)
            self._effect_cursor[name] = idx + 1
            eff = pool[idx]
            try:
                eff.setVolume(self._sfx_volume)  # type: ignore[attr-defined]
                eff.play()  # type: ignore[attr-defined]
                return
            except Exception:
                pass

        # Резервный путь через winsound, если QtMultimedia недоступен (и не offscreen)
        if winsound is not None and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            path = self._sfx_paths.get(name)
            if path is not None:
                try:
                    winsound.PlaySound(
                        str(path),
                        winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                    )
                except RuntimeError:
                    pass

    def shutdown(self) -> None:
        """Останавливает все активные аудиопотоки перед закрытием приложения."""
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        for pool in self._effects.values():
            for eff in pool:
                try:
                    eff.stop()  # type: ignore[attr-defined]
                except Exception:
                    pass
