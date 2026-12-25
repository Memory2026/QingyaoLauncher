"""生成内置试听曲（原创合成，无版权问题）。

做法：纯标准库合成 —— 加法合成 + ADSR 包络 + 延迟混响 + 软限幅，
每首 30~40 秒，先写 16bit wav，再交给 ffmpeg 压成 96kbps 单声道 mp3。
文件按「歌名 - 艺人.mp3」命名，音乐页从文件名解析显示。
"""

from __future__ import annotations

import json
import math
import os
import struct
import subprocess
import sys
import wave

SR = 44100
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "builtin_music")

# 每首：歌名、艺人、速度(bpm)、根音(Hz)、和弦进行(半音偏移)、旋律(相对根音的半音, 拍数)、音色
TRACKS = [
    ("竹影晨雾", "青瑶内置", 76, 220.0, [0, 5, 3, 7],
     [(0, 1), (4, 1), (7, 1), (12, 2), (7, 1), (4, 1), (2, 1), (0, 2), (2, 1), (4, 1), (7, 1), (5, 2)], "pad"),
    ("旧章方块", "青瑶内置", 92, 196.0, [0, 3, 7, 5],
     [(0, .5), (0, .5), (3, .5), (7, 1), (5, .5), (3, .5), (0, 1), (10, .5), (7, .5), (5, 1), (3, 1)], "pluck"),
    ("夜云长", "青瑶内置", 64, 174.6, [0, 5, 7, 10],
     [(0, 2), (7, 1), (10, 1), (12, 2), (10, 1), (7, 1), (5, 2), (3, 1), (2, 1), (0, 3)], "bell"),
    ("世间霜", "青瑶内置", 70, 164.8, [0, 4, 5, 7],
     [(0, 1.5), (5, .5), (7, 1), (4, 1), (5, 2), (4, 1), (0, 1), (7, 1), (5, 1), (4, 2)], "pad"),
    ("山脊晚风", "青瑶内置", 84, 246.9, [0, 5, 9, 7],
     [(0, 1), (5, 1), (9, 1), (12, 1), (9, 1), (7, 1), (5, 1), (2, 1), (0, 2), (7, 1), (5, 1), (7, 2)], "pluck"),
    ("星河渡口", "青瑶内置", 58, 146.8, [0, 3, 10, 7],
     [(0, 2), (3, 2), (7, 1), (10, 1), (12, 2), (10, 1), (7, 1), (3, 2), (0, 3)], "bell"),
    ("铁轨与稻香", "青瑶内置", 104, 261.6, [0, 4, 7, avid] if False else [0, 4, 7, 9],
     [(0, .5), (4, .5), (7, .5), (9, .5), (7, .5), (4, .5), (0, 1), (12, .5), (9, .5), (7, 1), (4, 1)], "pluck"),
    ("松间雪", "青瑶内置", 66, 185.0, [0, 2, 5, 9],
     [(0, 2), (5, 1), (9, 1), (7, 2), (5, 1), (2, 1), (0, 3), (7, 1), (5, 1), (2, 2)], "pad"),
]


def env(t: float, dur: float, attack: float, decay: float, sustain: float, release: float) -> float:
    if t < attack:
        return t / attack
    if t < attack + decay:
        return 1.0 - (1.0 - sustain) * (t - attack) / decay
    if t < dur:
        return sustain
    tail = t - dur
    if tail < release:
        return sustain * (1.0 - tail / release)
    return 0.0


def render(track, index: int) -> list[float]:
    name, artist, bpm, root, chords, melody, timbre = track
    beat = 60.0 / bpm
    loop_beats = sum(d for _, d in melody)
    # 两遍旋律 + 收尾
    bars = 2
    total = loop_beats * bars + 2.5
    n = int(total * SR)
    buf = [0.0] * n

    def semis(base: float, s: int) -> float:
        return base * (2 ** (s / 12))

    def add_note(start: float, dur: float, freq: float, amp: float, kind: str) -> None:
        s0 = int(start * SR)
        length = int((dur + 0.9) * SR)
        for k in range(length):
            i = s0 + k
            if i >= n:
                break
            t = k / SR
            if kind == "pad":
                e = env(t, dur, 0.25, 0.5, 0.55, 0.8)
                v = (math.sin(2 * math.pi * freq * t)
                     + 0.45 * math.sin(2 * math.pi * freq * 2 * t)
                     + 0.18 * math.sin(2 * math.pi * freq * 3 * t))
            elif kind == "pluck":
                e = env(t, dur, 0.004, 0.28, 0.08, 0.5)
                v = (math.sin(2 * math.pi * freq * t) * math.exp(-3.2 * t)
                     + 0.35 * math.sin(2 * math.pi * freq * 2 * t) * math.exp(-5.0 * t)
                     + 0.12 * math.sin(2 * math.pi * freq * 4 * t) * math.exp(-7.0 * t))
            else:  # bell
                e = env(t, dur, 0.002, 0.4, 0.05, 0.9)
                v = (math.sin(2 * math.pi * freq * t) * math.exp(-2.4 * t)
                     + 0.5 * math.sin(2 * math.pi * freq * 2.76 * t) * math.exp(-3.4 * t)
                     + 0.22 * math.sin(2 * math.pi * freq * 5.4 * t) * math.exp(-4.6 * t))
            # 轻微颤音，避免像电子表
            v *= 1.0 + 0.004 * math.sin(2 * math.pi * 5.2 * t)
            buf[i] += v * e * amp

    # 低音 + 和弦铺底（每小节一个和弦）
    for bar in range(bars):
        chord = chords[bar % len(chords)]
        add_note(bar * loop_beats * beat, loop_beats * beat * 0.95,
                 semis(root / 2, chord), 0.22, "pad")
        for off, amp in ((0, 0.10), (7, 0.07), (12, 0.05)):
            add_note(bar * loop_beats * beat, loop_beats * beat * 0.9,
                     semis(root / 2, chord + off), amp, "pad")
        # 低音根音
        add_note(bar * loop_beats * beat, beat * 1.6, semis(root / 4, chord), 0.30, "pluck")

    # 旋律两遍
    for bar in range(bars):
        pos = bar * loop_beats * beat
        chord = chords[bar % len(chords)]
        for step, dur in melody:
            add_note(pos, dur * beat * 0.92, semis(root, step + chord), 0.26, timbre)
            pos += dur * beat

    # 延迟混响：两条衰减回声，做出空间感
    for delay, gain in ((0.115, 0.28), (0.235, 0.16), (0.41, 0.09)):
        d = int(delay * SR)
        for i in range(n - d):
            buf[i + d] += buf[i] * gain

    # 软限幅 + 淡入淡出
    fade = int(0.6 * SR)
    out = []
    for i, v in enumerate(buf):
        v = math.tanh(v * 1.15) * 0.88
        if i < fade:
            v *= i / fade
        if i > n - fade:
            v *= (n - i) / fade
        out.append(v)
    return out


def write_wav(path: str, samples: list[float]) -> None:
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples))


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    made = []
    for i, track in enumerate(TRACKS):
        name, artist = track[0], track[1]
        samples = render(track, i)
        tmp = os.path.join(OUT, f"_{i}.wav")
        mp3 = os.path.join(OUT, f"{name} - {artist}.mp3")
        write_wav(tmp, samples)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp,
                        "-codec:a", "libmp3lame", "-b:a", "96k", "-ac", "1", mp3], check=True)
        os.remove(tmp)
        secs = len(samples) / SR
        made.append((mp3, secs, os.path.getsize(mp3)))
        print(f"{os.path.basename(mp3)}  {secs:.1f}s  {os.path.getsize(mp3)/1024:.0f}KB")
    manifest = {"tracks": [
        {"name": name, "artist": artist,
         "file": f"{name} - {artist}.mp3",
         "seconds": round(len(render(track, i)) / SR)}
        for i, track in enumerate(TRACKS)
        for name, artist in [(track[0], track[1])]
    ]}
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    total = sum(s for _, _, s in made)
    print(f"共 {len(made)} 首，合计 {total/1024/1024:.2f}MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
