"""准备统一发件与现场记录。接收器只接收录音样本与配置名。"""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
import soundfile as sf
from .audio_io import read_wav, write_wav
from .modem import RATE, modulate, decode
from .config import CONFIGS
from .protocol import build_packet

ENVIRONMENTS = ("quiet", "mild", "strong")
TEXTS = ("HELLO, ACOUSTIC 001!", "Lab #2: FSK test OK!")
COMMON = ("tx_device", "rx_device", "tx_volume", "rx_gain", "noise_device",
          "noise_source", "noise_position")


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def publish(src, dst):
    """同目录临时文件写完后发布，已有证据不可覆盖。"""
    if os.name == "nt":
        os.rename(src, dst)
    else:
        os.link(src, dst)


def write_new(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = Path(f.name)
    try:
        name.write_bytes(content)
        publish(name, path)
    finally:
        name.unlink(missing_ok=True)


def json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8")


def trial_dir(root, config, env, trial):
    if config not in CONFIGS or env not in ENVIRONMENTS or trial not in (1, 2):
        raise ValueError("配置、环境或轮次不在实验计划内。")
    return Path(root) / config / env / f"trial_{trial}"


def prepare(root):
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    path = root / "study.json"
    if not path.exists():
        write_new(path, json_bytes(dict(texts=TEXTS, distance_m=None,
                  **dict.fromkeys(COMMON, ""), noise_volume={"quiet":"off","mild":"","strong":""})))
    study = load_json(path)
    texts = study["texts"]
    if len(texts) != 2 or texts[0] == texts[1]:
        raise ValueError("实验需要两段不同的 20 字符原文。")
    for text in texts:
        build_packet(text)
    for config in CONFIGS:
        for i, text in enumerate(texts, 1):
            signal = modulate(text, config)
            for env in ENVIRONMENTS:
                folder = trial_dir(root, config, env, i)
                folder.mkdir(exist_ok=True, parents=True)
                sent, tx = folder/"send.txt", folder/"tx.wav"
                if not sent.exists():
                    write_new(sent, text.encode("ascii"))
                if sent.read_bytes() != text.encode("ascii"):
                    raise ValueError(f"已有发送原文与统一计划冲突：{sent}")
                if not tx.exists():
                    write_wav(tx, signal)
                else:
                    verify_tx(tx, signal)


def verify_tx(path, expected):
    import numpy as np
    info = sf.info(path)
    if (info.samplerate != RATE or info.channels != 1 or info.frames != len(expected)
            or info.subtype != "PCM_16" or not np.allclose(
                read_wav(path), expected, atol=1/32768, rtol=0)):
        raise ValueError(f"tx.wav 与本轮发送配置或文本不符：{path}")


def conditions(study):
    import math
    if not all(isinstance(study.get(k), str) and study[k].strip() for k in COMMON):
        raise ValueError("请先在 study.json 填写设备、音量、增益及噪声源和位置。")
    distance = study.get("distance_m")
    if type(distance) not in (int, float) or not math.isfinite(distance) or distance <= 0:
        raise ValueError("请填写实际距离 distance_m（米，大于零）。")
    noise = study.get("noise_volume", {})
    if not all(isinstance(noise.get(k), str) and noise[k].strip() for k in ENVIRONMENTS):
        raise ValueError("请填写三个环境对应的实际干扰音量。")
    if noise["mild"].strip() == noise["strong"].strip():
        raise ValueError("请分别填写轻度和较强噪声的实际音量。")
    return {key: study[key] for key in (*COMMON, "distance_m", "noise_volume")}


def archive(root, config, env, trial, rx_path=None, *, air=False):
    from datetime import datetime
    if not air:
        raise ValueError("仅限已实际经过扬声器、空气和另一设备麦克风的录音，请核实后使用 --air。")
    root = Path(root)
    folder = trial_dir(root, config, env, trial)
    meta = folder/"metadata.json"
    if meta.exists():
        raise FileExistsError(f"本轮已归档：{meta}")
    study = load_json(root/"study.json")
    controls = conditions(study)
    for previous in root.glob("*/*/trial_*/metadata.json"):
        if load_json(previous)["controls"] != controls:
            raise ValueError("现场条件与已归档批次不一致，请核对 study.json。")
    sent = (folder/"send.txt").read_bytes().decode("ascii")
    if sent != study["texts"][trial-1]:
        raise ValueError("发送原文与批次计划不一致。")
    tx = folder/"tx.wav"
    verify_tx(tx, modulate(sent, config))
    target = folder/"rx.wav"
    source = Path(rx_path) if rx_path else target
    if not source.is_file():
        raise FileNotFoundError(source)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        staging = Path(staging)
        snap = staging/"rx.wav"
        shutil.copyfile(source, snap)
        if digest(snap) == digest(tx):
            raise ValueError("录音文件与发送 WAV 完全相同，请选择实际麦克风录音。")
        result = decode(read_wav(snap), config)
        if target.exists():
            if digest(target) != digest(snap):
                raise FileExistsError(f"已有另一份录音：{target}")
        else:
            publish(snap, target)
        recovered = folder/"rec.txt"
        raw = result.text.encode("utf8")
        if not recovered.exists():
            write_new(recovered, raw)
        if recovered.read_bytes() != raw:
            raise ValueError("现有 rec.txt 与此次解码不符。")
        cfg = CONFIGS[config]
        record = dict(source="real_air", recorded_by="operator_attestation",
                      archived_at=datetime.now().astimezone().isoformat(),
                      config=config, environment=env, trial=trial, order=cfg.order,
                      symbol_ms=cfg.symbol_ms, coding=cfg.coding, sample_rate=RATE,
                      duration_s=sf.info(tx).frames / RATE, controls=controls,
                      sent_text=sent, received_text=result.text, payload_hex=result.payload.hex(),
                      detected=result.detected, start_sample=result.start_sample,
                      sync_score=result.score, checksum_ok=result.checksum_ok, reason=result.reason,
                      sha256={p.name: digest(p) for p in (target, tx, folder/"send.txt", recovered)})
        write_new(meta, json_bytes(record))
        return record
