"""生成供离线 GUI 演示的模拟文件；两个 WAV 均为合成信号。"""
from pathlib import Path
import sys
import json
import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from src.audio_io import read_wav, write_wav
from src.modem import RATE, decode, modulate


def main():
    out = Path(__file__).resolve().parent / "SIMULATED"
    out.mkdir(exist_ok=True)
    tx_path, rx_path = out / "tx.wav", out / "rx.wav"
    if any(path.exists() for path in (tx_path, rx_path, out/"simulation.json")):
        raise SystemExit("此示例已存在。要重新生成，请先将 SIMULATED 目录移至其他位置。")
    rng = np.random.default_rng(20261205)
    text = "HELLO, ACOUSTIC 001!"
    signal = modulate(text)
    lead, tail = 23719, 18137
    x = np.pad(.4 * signal, (lead, tail))
    x += rng.normal(0, .050, len(x))
    write_wav(tx_path, signal)
    write_wav(rx_path, x)
    result = decode(read_wav(rx_path))
    stats = dict(source="synthetic_software_demonstration", config="Baseline",
                 seed=20261205, gain=.4, noise_std=.050, sent=text,
                 prefix_samples=lead, suffix_samples=tail, sample_rate=RATE,
                 decoded=result.text, start_sample=result.start_sample,
                 checksum_ok=result.checksum_ok)
    (out / "simulation.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    if not result.checksum_ok or result.text != text:
        raise SystemExit("模拟示例解码失败，请保留记录并检查。")


if __name__ == "__main__":
    main()
