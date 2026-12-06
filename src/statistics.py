"""Recompute the 42 trial records and course metrics from the archived files."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .config import CONFIGS
from .experiment import ENVIRONMENTS, conditions, digest
from .modem import RATE
from .protocol import build_packet

RAW = ("tx.wav", "rx.wav", "send.txt", "rec.txt")
METRICS = {"accuracy": ("Character accuracy (%)", 100),
           "throughput_bps": ("Effective throughput (bit/s)", 1)}


def _read_trial(path, name, env, trial):
    meta = json.loads((path / "metadata.json").read_bytes().decode("utf-8"))
    if (meta["source"], meta["config"], meta["environment"], meta["trial"]) != (
            "real_air", name, env, trial) or type(meta["trial"]) is not int:
        raise ValueError("实测来源或轮次标识与归档路径不一致")
    for filename in RAW:
        if digest(path / filename) != meta["sha256"][filename]:
            raise ValueError(f"{filename} 的 SHA-256 与归档记录不符")
    sent = (path / "send.txt").read_bytes().decode("utf-8")
    rec = (path / "rec.txt").read_bytes().decode("utf-8")
    build_packet(sent)
    detected, checked = meta["detected"], meta["checksum_ok"]
    if type(detected) is not bool or (detected and type(checked) is not bool):
        raise ValueError("检出与 XOR 状态无效")
    if not detected and (rec or checked is not None):
        raise ValueError("未解出完整包却记录了文本或 XOR 结论")
    if len(rec) > 20:
        raise ValueError("恢复文本超出 20 个字符")
    tx = sf.info(path / "tx.wav")
    rx = sf.info(path / "rx.wav")
    if (tx.samplerate != RATE or tx.channels != 1 or tx.frames != CONFIGS[name].frame_samples
            or rx.samplerate != RATE or rx.frames <= 0):
        raise ValueError("WAV 采样率、时长或发送声道数异常")
    start = meta["start_sample"]
    if ((detected and start is None) or
            (start is not None and (type(start) is not int or not 0 <= start < rx.frames))):
        raise ValueError("起点不在录音范围内")
    duration = tx.frames / RATE
    if not np.isclose(meta["duration_s"], duration, rtol=0, atol=1e-9):
        raise ValueError("记录的发送时长与 tx.wav 不符")
    controls = conditions(meta["controls"])
    correct = sum(a == b for a, b in zip(sent, rec)) if detected else 0
    # CSV contains escaped text so embedded CR, LF, NUL, and leading spaces survive analysis.
    return dict(status="recorded", detected=detected, checksum_ok=checked, start_sample=start,
                sent_json=json.dumps(sent, ensure_ascii=False),
                received_json=json.dumps(rec, ensure_ascii=False), correct_chars=correct,
                duration_s=duration, controls_json=json.dumps(controls, sort_keys=True, ensure_ascii=False))


def _plot(groups, metric, destination):
    label, scale = METRICS[metric]
    fig = Figure(figsize=(10, 4), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(1, 3, sharey=True, sharex=True)
    max_value = 100 if metric == "accuracy" else max(
        1, groups[metric].dropna().max() if groups[metric].notna().any() else 1)
    for env, ax in zip(ENVIRONMENTS, axes):
        rows = groups[groups.environment == env]
        for index, value in enumerate(rows[metric]):
            if pd.isna(value):
                ax.text(.025, index, "NA", transform=ax.get_yaxis_transform(),
                        va="center", color="0.43", fontsize=9)
            else:
                scaled = value * scale
                ax.barh(index, scaled, height=.46, color="0.38")
                # Mark a measured zero at the axis origin, just like any other numeric observation.
                ax.plot(scaled, index, "o", ms=3, color="black", clip_on=False)
                ax.annotate(f"{scaled:.1f}", (scaled, index), (4, 0),
                            textcoords="offset points", va="center", fontsize=8)
        ax.set(title=env.capitalize(), yticks=range(len(CONFIGS)), yticklabels=list(CONFIGS),
               ylim=(len(CONFIGS)-.5, -.5), xlim=(0, max_value*1.19))
        ax.grid(axis="x", alpha=.2)
        ax.set_axisbelow(True)
    fig.suptitle(label)
    fig.supxlabel("NA = awaiting both real-air trials", fontsize=10)
    fig.savefig(destination, dpi=180)


def summarize(data_dir, results_dir):
    data, out = Path(data_dir), Path(results_dir)
    if not data.is_dir():
        raise ValueError(f"实测数据目录不存在：{data}")
    records, groups = [], []
    expected_dirs = {data / name / env / f"trial_{i}"
                     for name in CONFIGS for env in ENVIRONMENTS for i in (1, 2)}
    for entry in data.rglob("*"):
        if ((entry.name in (*RAW, "metadata.json") and entry.parent not in expected_dirs)
                or (entry.is_dir() and entry.name.startswith("trial_") and entry not in expected_dirs)):
            raise ValueError(f"归档路径未列入 42 轮计划：{entry}")
    texts, common_settings = {}, None
    for name in CONFIGS:
        for env in ENVIRONMENTS:
            completed = []
            for trial in (1, 2):
                path = data / name / env / f"trial_{trial}"
                row = dict(config=name, environment=env, trial=trial, status="pending")
                if path.exists() and not path.is_dir():
                    raise ValueError(f"轮次路径不是目录：{path}")
                if path.is_dir() and not (path / "metadata.json").exists():
                    files = {f.name for f in path.iterdir() if f.is_file()}
                    if files:
                        if not ({"tx.wav", "send.txt"} <= files and files <= set(RAW)
                                and ("rec.txt" not in files or "rx.wav" in files)):
                            raise ValueError(f"未归档轮次中存在不完整或无法识别的文件：{path}")
                        row["status"] = "awaiting_archive" if "rx.wav" in files else "prepared"
                if (path / "metadata.json").exists():
                    try:
                        info = _read_trial(path, name, env, trial)
                        if texts.setdefault(trial, info["sent_json"]) != info["sent_json"]:
                            raise ValueError("相同测试编号的发送文本不一致")
                        if len(texts) == 2 and texts[1] == texts[2]:
                            raise ValueError("两个测试编号的发送文本相同")
                        if common_settings is None:
                            common_settings = info["controls_json"]
                        elif common_settings != info["controls_json"]:
                            raise ValueError("实测设备或预设控制条件不一致")
                    except (OSError, TypeError, ValueError, RuntimeError, KeyError) as exc:
                        raise ValueError(f"{path}：{exc}") from exc
                    row.update(info)
                    completed.append(info)
                records.append(row)
            group = dict(config=name, environment=env, trials_recorded=len(completed),
                         status="complete" if len(completed) == 2 else "pending",
                         correct_chars=None, duration_s=None, detected_count=None,
                         xor_pass_count=None, accuracy=None, throughput_bps=None)
            if len(completed) == 2:
                correct = sum(t["correct_chars"] for t in completed)
                duration = sum(t["duration_s"] for t in completed)
                group.update(correct_chars=correct, duration_s=duration,
                             detected_count=sum(t["detected"] for t in completed),
                             xor_pass_count=sum(t["checksum_ok"] is True for t in completed),
                             accuracy=correct/40, throughput_bps=8*correct/duration)
            groups.append(group)
    grouped = pd.DataFrame(groups)
    baseline = grouped[grouped.config == "Baseline"].set_index("environment")
    for metric, delta, scale in (("accuracy", "delta_accuracy_pp", 100),
                                 ("throughput_bps", "delta_throughput_bps", 1)):
        grouped[metric] = pd.to_numeric(grouped[metric])
        reference = grouped["environment"].map(pd.to_numeric(baseline[metric]))
        grouped[delta] = (grouped[metric] - reference) * scale
    columns = ["config", "environment", "trial", "status", "detected", "checksum_ok",
               "start_sample", "sent_json", "received_json", "correct_chars", "duration_s",
               "controls_json"]
    trials = pd.DataFrame(records, columns=columns)
    params = pd.DataFrame([
        dict(config=name, order=cfg.order, symbol_ms=cfg.symbol_ms, coding=cfg.coding,
             coded_body_bits=cfg.data_bits, packet_samples=cfg.frame_samples,
             theoretical_duration_s=cfg.frame_samples / RATE,
             error_free_payload_bps=160 * RATE / cfg.frame_samples)
        for name, cfg in CONFIGS.items()
    ])
    out.mkdir(parents=True, exist_ok=True)
    for title, frame in (("trials", trials), ("summary", grouped), ("parameters", params)):
        frame.to_csv(out / f"{title}.csv", index=False, encoding="utf-8-sig")
    for metric, file in (("accuracy", "accuracy"), ("throughput_bps", "throughput")):
        _plot(grouped, metric, out / f"{file}.png")
    return grouped
