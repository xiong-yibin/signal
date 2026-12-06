"""48 kHz WAV and blocking PortAudio operations used by the CLI and the GUI."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import os

import numpy as np
import soundfile as sf

from .modem import RATE


def read_wav(path):
    """Read the complete recording, selecting the strongest channel for demodulation."""
    with sf.SoundFile(path) as source:
        if source.format not in {"WAV", "WAVEX", "RF64"}:
            raise ValueError("请选择 WAV 文件。")
        if source.samplerate != RATE:
            raise ValueError(f"采样率为 {source.samplerate} Hz，协议要求 {RATE} Hz。")
        data = source.read(dtype="float64", always_2d=True)
    if len(data) == 0 or not np.isfinite(data).all():
        raise ValueError("录音为空或含非有限采样值。")
    # Averaging microphones of opposite polarity could cancel the carrier.
    channel = int(np.argmax(np.sum(data * data, axis=0)))
    return data[:, channel]


def write_wav(path, x):
    """Publish a complete mono PCM16 file without replacing an existing recording."""
    target = Path(path)
    samples = np.asarray(x)
    if (samples.ndim != 1 or not samples.size or not np.isrealobj(samples)
            or not np.isfinite(samples).all() or samples.min() < -1 or samples.max() > 1):
        raise ValueError("写入 WAV 需要幅值在 [-1, 1] 内的非空单声道实数信号。")
    if target.exists():
        raise FileExistsError(f"文件已存在，请选择新路径：{target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        sf.write(temporary, samples.astype("float64", copy=False), RATE, format="WAV", subtype="PCM_16")
        # Windows rename and POSIX link both fail if the destination appeared meanwhile.
        if os.name == "nt":
            os.rename(temporary, target)
        else:
            os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _sounddevice():
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        raise RuntimeError("无法加载 SoundDevice / PortAudio，请检查音频依赖。") from exc
    return sounddevice


def list_devices():
    sd = _sounddevice()
    try:
        devices = sd.query_devices()
    except sd.PortAudioError as exc:
        raise RuntimeError(f"无法枚举音频设备：{exc}") from exc
    return [dict(d, index=i) for i, d in enumerate(devices)]


def play_wav(path, device=None):
    data = read_wav(path).astype("float32")
    sd = _sounddevice()
    try:
        sd.play(data, samplerate=RATE, device=device)
        status = sd.wait()
    except (sd.PortAudioError, ValueError) as exc:
        raise RuntimeError(f"播放失败，请确认输出设备支持 {RATE} Hz：{exc}") from exc
    if status:
        raise RuntimeError(f"播放设备报告数据流异常：{status}")


def record_wav(path, seconds, device=None):
    target = Path(path)
    if target.exists():
        raise FileExistsError(f"文件已存在，请选择新路径：{target}")
    if not np.isfinite(seconds) or seconds <= 0 or round(seconds * RATE) < 1:
        raise ValueError("录音时长必须为正数，且至少包含一个采样点。")
    sd = _sounddevice()
    try:
        data = sd.rec(round(seconds * RATE), samplerate=RATE, channels=1,
                      dtype="float32", device=device)
        status = sd.wait()
    except (sd.PortAudioError, ValueError) as exc:
        raise RuntimeError(f"录音失败，请确认麦克风权限及 {RATE} Hz 输入设备：{exc}") from exc
    # Preserve the original capture even if PortAudio flagged an overflow.
    write_wav(target, data[:, 0])
    if status:
        raise RuntimeError(f"原始录音已保存在 {target}。设备报告数据流异常：{status}")
