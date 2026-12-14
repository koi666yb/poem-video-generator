"""代码合成古风轻音乐：五声音阶拨弦 + 柔和铺底 + 稀疏旋律。

拨弦用 Karplus-Strong 算法模拟，不依赖任何音频素材，合成结果可自由使用。
"""
import math
import wave
from pathlib import Path

import numpy as np

SR = 44100

# D 大调五声音阶（宫商角徵羽）与低音根音，值为 MIDI 音高
SCALE = {"D": 62, "E": 64, "F#": 66, "A": 69, "B": 71,
         "D5": 74, "E5": 76, "F#5": 78, "A5": 81, "B5": 83, "D6": 86, "G": 67}
LOW = {"D": 50, "B": 47, "G": 43, "A": 45}

# 和弦进行 D - Bm - G - A，每小节一个，循环
CHORDS = [
    ("D", ["D", "F#", "A", "D5", "A", "F#"]),
    ("B", ["B", "D", "F#", "B", "F#", "D"]),
    ("G", ["D", "G", "B", "D5", "B", "G"]),
    ("A", ["E", "A", "B", "E5", "B", "A"]),
]

# 稀疏主旋律：小节号（20 小节一轮）-> [(拍, 音名)]，留白多，给朗读让位
MELODY = {
    1: [(0, "F#5"), (2, "E5")], 2: [(0, "D5"), (3, "B")],
    3: [(1, "A"), (2.5, "B")], 5: [(0, "A5"), (2, "F#5")],
    6: [(0, "E5"), (2, "D5")], 7: [(1, "B"), (3, "A")],
    9: [(0, "F#5"), (1.5, "A5"), (3, "F#5")], 10: [(0, "E5"), (2, "D5")],
    11: [(0, "B"), (2, "D5")], 13: [(0, "A5"), (2.5, "F#5")],
    14: [(0, "E5")], 15: [(1, "D5"), (3, "B")],
    17: [(0, "F#5"), (2, "E5")], 18: [(0, "D5")],
}


def _freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _pluck(f, dur=2.8, bright=0.996):
    """Karplus-Strong 拨弦。"""
    n = int(SR * dur)
    period = max(2, int(SR / f))
    rng = np.random.default_rng(int(f * 10) % 99991)
    line = rng.uniform(-1, 1, period)
    line = np.convolve(line, np.ones(4) / 4, mode="same")  # 平滑初始噪声，音色更柔
    out = np.zeros(n)
    idx, prev = 0, 0.0
    for i in range(n):
        cur = line[idx]
        out[i] = cur
        line[idx] = bright * 0.5 * (cur + prev)
        prev = cur
        idx = (idx + 1) % period
    return out * np.exp(-np.linspace(0, 3.2, n))


def _pad(f, dur):
    n = int(SR * dur)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2 * t)
            + 0.22 * np.sin(2 * np.pi * f * 3 * t))
    attack, release = int(SR * 1.2), int(SR * 1.8)
    env = np.ones(n)
    env[:attack] = np.linspace(0, 1, attack) ** 2
    env[-release:] = np.linspace(1, 0, release) ** 2
    return tone * env


def _bell(f, dur=3.5):
    n = int(SR * dur)
    t = np.arange(n) / SR
    tone = (np.sin(2 * np.pi * f * t) + 0.45 * np.sin(2 * np.pi * f * 2.76 * t)
            + 0.18 * np.sin(2 * np.pi * f * 5.4 * t))
    return tone * np.exp(-2.4 * t)


def synthesize_music(path, duration, bpm=72):
    """合成指定时长的配乐并写成 WAV 文件。"""
    n_total = int(SR * duration)
    buf = np.zeros((n_total, 2), dtype=np.float64)
    beat = 60 / bpm
    bar_len = beat * 4
    bars = math.ceil(duration / bar_len) + 1
    cache = {}

    def pluck(midi):
        if midi not in cache:
            cache[midi] = _pluck(_freq(midi))
        return cache[midi]

    def add(start, sig, vol, pan=0.0):
        i0 = int(start * SR)
        i1 = min(n_total, i0 + len(sig))
        if i0 >= n_total or i1 <= i0:
            return
        seg = sig[:i1 - i0] * vol
        buf[i0:i1, 0] += seg * (1 - max(pan, 0) * 0.6)
        buf[i0:i1, 1] += seg * (1 + min(pan, 0) * 0.6)

    for bar in range(bars):
        t0 = bar * bar_len
        root, arp = CHORDS[bar % len(CHORDS)]
        add(t0, pluck(LOW[root]), 0.50, pan=-0.1)                    # 低音根音
        if bar % 2 == 1:
            add(t0 + beat * 2, pluck(LOW[root] + 7), 0.28, pan=-0.1)
        add(t0, _pad(_freq(LOW[root] + 12), bar_len + 1.5), 0.055)   # 铺底和弦
        add(t0, _pad(_freq(LOW[root] + 19), bar_len + 1.5), 0.040)
        for i in range(8):                                            # 琶音
            vol = 0.30 if i % 2 == 0 else 0.20
            if bar == 0 and i < 2:
                vol *= 0.5
            add(t0 + i * beat / 2, pluck(SCALE[arp[i % len(arp)]]), vol,
                pan=-0.25 if i % 2 == 0 else 0.25)
        for beat_at, note in MELODY.get(bar % 20, []):                # 主旋律
            add(t0 + beat_at * beat, pluck(SCALE[note]), 0.42, pan=0.05)
        if bar % 4 == 3:                                              # 轻钟声点缀
            add(t0 + beat * 3, _bell(_freq(SCALE["D6"])), 0.10, pan=0.3)

    # 两级简单回声营造空间感
    for delay_s, gain in [(0.42, 0.22), (0.83, 0.10)]:
        delay = int(SR * delay_s)
        echo = np.zeros_like(buf)
        echo[delay:] = buf[:-delay] * gain
        buf = buf + echo

    fade_in, fade_out = int(SR * 2.0), int(SR * 4.0)
    if n_total > fade_in + fade_out:
        buf[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
        buf[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
    peak = np.abs(buf).max() or 1.0
    buf = buf / peak * 0.82

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((buf * 32767).astype(np.int16).tobytes())
    return path
