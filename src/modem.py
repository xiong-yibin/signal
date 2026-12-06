from dataclasses import dataclass
import numpy as np
from .config import get_config
from .coding import encode_bits, decode_bits
from .protocol import PREAMBLE, build_packet, parse_packet

RATE = 48_000
SYNC_N = 480
PRE_BITS = np.unpackbits(np.frombuffer(PREAMBLE, dtype=np.uint8))
BASELINE = "Baseline"


@dataclass(frozen=True)
class Reception:
    detected: bool
    start_sample: int | None
    text: str = ""
    payload: bytes = b""
    checksum_ok: bool | None = None
    score: float = 0.
    reason: str = ""


def tones(symbols, frequencies, n, amplitude):
    # 连续相位，任意频率切换时振幅保持连续。
    step = 2 * np.pi / RATE * np.repeat(frequencies[symbols], n)
    phase = np.r_[0., np.cumsum(step[:-1])]
    return amplitude * np.sin(phase)


def decisions(samples, frequencies, n):
    # shape: (symbols, samples) @ (samples, frequencies)
    phase = (2 * np.pi / RATE) * np.outer(np.arange(n), frequencies)
    z = samples.reshape(-1, n) @ np.exp(-1j * phase)
    return np.argmax(abs(z) ** 2, axis=1)


def modulate(text, config=BASELINE, amplitude=.5):
    cfg = get_config(config)
    if not 0 < amplitude <= 1:
        raise ValueError("振幅必须在 (0, 1]。")
    body = np.frombuffer(build_packet(text)[2:], dtype=np.uint8)
    coded = encode_bits(np.unpackbits(body), cfg.coding)
    k = cfg.bits_per_symbol
    groups = coded.reshape(-1, k)
    # MSB 在前，组的无符号整数值就是从低到高的频率下标。
    indices = groups @ (1 << np.arange(k-1, -1, -1))
    return np.r_[tones(PRE_BITS, np.array([2000., 3000.]), SYNC_N, amplitude),
                 tones(indices, np.linspace(2000, 3000, cfg.order),
                       cfg.samples_per_symbol, amplitude)]


def synchronize(x, max_start=None):
    """在完整录音中逐段搜索。返回最佳起点、前导码得分。"""
    n = SYNC_N
    limit = len(x) - 16 * n + 1
    if max_start is not None:
        limit = min(limit, max_start + 1)
    best, best_score = None, 0.
    signs = 2 * PRE_BITS.astype(float) - 1
    for base in range(0, limit, RATE):
        stop = min(base + RATE, limit)
        y = x[base:stop + 16*n - 1]
        def prefix(a):
            return np.r_[0, np.cumsum(a)]
        total = prefix(y*y)
        pos = np.arange(len(y))
        powers = []
        for f in (2000, 3000):
            # 矩形窗与正交正弦/余弦的滑动相关，用累加和得到每个位置的能量。
            acc = prefix(y * np.exp((-2j*np.pi*f/RATE) * pos))
            powers.append(abs(acc[n:] - acc[:-n]) ** 2)
        # 以每个窗口总能量归一化，低相关的纯噪声得分接近零。
        contrast = (powers[1] - powers[0]) / np.maximum(
            (n/2) * (total[n:] - total[:-n]), 1e-15)
        def scores(starts):
            evidence = contrast[starts[:, None] + n*np.arange(16)] * signs
            return np.where((evidence > 0).sum(axis=1) >= 14,
                            evidence.mean(axis=1), 0.)
        step = 24
        coarse = np.unique(np.r_[np.arange(0, stop-base, step), stop-base-1])
        center = coarse[np.argmax(scores(coarse))]
        fine = np.arange(max(0, center-step), min(stop-base, center+step+1))
        values = scores(fine)
        idx = int(np.argmax(values))
        if values[idx] > best_score + 1e-12:
            best, best_score = int(base + fine[idx]), float(values[idx])
    return (best if best_score >= .20 else None), best_score


def decode(signal, config=BASELINE):
    x = np.asarray(signal, dtype=float)
    cfg = get_config(config)
    if x.ndim != 1 or not np.isfinite(x).all():
        raise ValueError("需要有限值单声道信号及有效配置。")
    frame_samples = cfg.frame_samples
    start, score = synchronize(x, len(x) - frame_samples)
    if start is None:
        start, score = synchronize(x)
    if start is None:
        return Reception(False, None, score=score, reason="未检测到前导码")
    end = start + frame_samples
    if end > len(x):
        return Reception(False, start, score=score, reason="检测到前导码，但数据包不完整")
    symbols = decisions(x[start+16*SYNC_N:end], np.linspace(2000, 3000, cfg.order),
                        cfg.samples_per_symbol)
    shifts = np.arange(cfg.bits_per_symbol - 1, -1, -1)
    coded = ((symbols[:, None] >> shifts) & 1).ravel()
    bits = decode_bits(coded[:cfg.data_bits], cfg.coding)
    packet = parse_packet(PREAMBLE + np.packbits(bits).tobytes())
    return Reception(True, start, packet.text, packet.payload, packet.checksum_ok, score)
