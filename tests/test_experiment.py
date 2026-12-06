"""临时目录中的合成夹具，模拟操作者调用归档以测试逻辑。"""
import json
import numpy as np
import pytest
from src.audio_io import write_wav
from src.experiment import prepare, archive, load_json, trial_dir, TEXTS, COMMON
from src.modem import modulate


def test_prepare_then_archive_and_protect_source(tmp_path):
    root = tmp_path / "fixture"
    prepare(root)
    prepare(root)
    assert len(list(root.rglob("tx.wav"))) == 42
    assert not list(root.rglob("metadata.json")) and not list(root.rglob("rx.wav"))
    p = root / "study.json"
    settings = load_json(p)
    settings.update({k:"fixture" for k in COMMON}, distance_m=0.5,
                    noise_volume=dict(quiet="off", mild="fixture20", strong="fixture40"))
    p.write_text(json.dumps(settings), encoding="utf8")
    d = trial_dir(root, "A1", "quiet", 1)
    source = tmp_path/"synthetic.wav"
    write_wav(source, np.pad(modulate(TEXTS[0], "A1"), (701, 3000)))
    with pytest.raises(ValueError, match="air"):
        archive(root, "A1", "quiet", 1, source)
    with pytest.raises(ValueError, match="完全相同"):
        archive(root, "A1", "quiet", 1, d/"tx.wav", air=True)
    record = archive(root, "A1", "quiet", 1, source, air=True)
    assert record["duration_s"] == 1 and record["checksum_ok"]
    assert (d/"rec.txt").read_bytes() == TEXTS[0].encode()
    assert (d/"rx.wav").read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        archive(root, "A1", "quiet", 1, source, air=True)
    # 无包时保留原始录音，以未检出归档。
    missing = trial_dir(root, "A1", "quiet", 2)
    write_wav(missing/"rx.wav", np.zeros(96000))
    record = archive(root, "A1", "quiet", 2, air=True)
    assert not record["detected"] and record["checksum_ok"] is None
    assert (missing/"rec.txt").read_bytes() == b""
