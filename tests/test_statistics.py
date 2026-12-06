"""Temporary, explicitly synthetic archive fixtures for metric verification."""
import json

import numpy as np
import pandas as pd
import pytest
import soundfile as sf

from src.config import CONFIGS
from src.experiment import COMMON, digest
from src.statistics import summarize

TEXTS = (" A!b~0123456789xyz? ", "B" * 20)


def fixture(root, config, env, trial, received, checksum):
    path = root / config / env / f"trial_{trial}"
    path.mkdir(parents=True)
    n = CONFIGS[config].frame_samples
    # No evidence files from these synthetic fixtures leave pytest's temporary directory.
    sf.write(path / "tx.wav", np.zeros(n), 48000)
    sf.write(path / "rx.wav", np.zeros(n + 500), 48000)
    (path / "send.txt").write_bytes(TEXTS[trial-1].encode("utf-8"))
    (path / "rec.txt").write_bytes(received.encode("utf-8"))
    controls = dict.fromkeys(COMMON, "synthetic-fixture")
    controls.update(distance_m=1, noise_volume=dict(quiet="off", mild="1", strong="2"))
    meta = dict(source="real_air", config=config, environment=env, trial=trial,
                detected=checksum is not None, checksum_ok=checksum,
                start_sample=221 if checksum is not None else None, duration_s=n/48000,
                controls=controls, sha256={f.name: digest(f) for f in path.iterdir()})
    (path / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return path


def test_metrics_from_raw_files_nullable_groups_and_plots(tmp_path):
    data, out = tmp_path / "Data", tmp_path / "Results"
    # CR-LF must occupy two erroneous positions; universal newline conversion would shift the suffix.
    damaged = TEXTS[0][:2] + "\r\n" + TEXTS[0][4:-1]
    fixture(data, "Baseline", "quiet", 1, damaged, False)
    fixture(data, "Baseline", "quiet", 2, "", None)
    for trial in (1, 2):
        fixture(data, "Baseline", "strong", trial, "", None)
    fixture(data, "A1", "quiet", 1, TEXTS[0], True)
    prepared = data / "C2" / "mild" / "trial_1"
    prepared.mkdir(parents=True)
    for file in ("send.txt", "tx.wav", "rx.wav"):
        (prepared / file).touch()
    table = summarize(data, out)
    first = table.iloc[0]
    assert first.correct_chars == 17 and first.accuracy == 17/40
    assert first.throughput_bps == pytest.approx(17*8/(2*1.84))
    assert first.detected_count == 1 and first.xor_pass_count == 0
    assert table.iloc[2].accuracy == 0 and table.iloc[2].throughput_bps == 0
    assert pd.isna(table.iloc[3].accuracy) and table.iloc[3].trials_recorded == 1
    trials = pd.read_csv(out / "trials.csv", keep_default_na=False)
    assert len(trials) == 42 and json.loads(trials.iloc[0].received_json) == damaged
    assert trials.loc[(trials.config=="C2") & (trials.environment=="mild")
                      & (trials.trial==1), "status"].item() == "awaiting_archive"
    assert len(pd.read_csv(out / "summary.csv")) == 21
    assert len(pd.read_csv(out / "parameters.csv")) == 7
    for file in ("accuracy.png", "throughput.png"):
        assert (out / file).read_bytes().startswith(b"\x89PNG\r\n")


def test_all_pending_and_prepared(tmp_path):
    data, out = tmp_path / "Data", tmp_path / "Results"
    prepared = data / "Baseline" / "quiet" / "trial_1"
    prepared.mkdir(parents=True)
    (prepared / "tx.wav").touch()
    (prepared / "send.txt").touch()
    table = summarize(data, out)
    assert len(table) == 21 and table.accuracy.isna().all() and table.throughput_bps.isna().all()
    assert pd.read_csv(out / "trials.csv").iloc[0].status == "prepared"


def test_reject_tampering_and_simulation(tmp_path):
    data = tmp_path / "Data"
    trial = fixture(data, "C2", "mild", 1, TEXTS[0], True)
    (trial / "rec.txt").write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        summarize(data, tmp_path / "Results")
    info = trial / "metadata.json"
    meta = json.loads(info.read_text(encoding="utf8"))
    meta["source"] = "simulation"
    info.write_text(json.dumps(meta), encoding="utf8")
    with pytest.raises(ValueError, match="来源"):
        summarize(data, tmp_path / "Results")
