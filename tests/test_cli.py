"""The receive subprocess runs in a directory containing only a synthetic rx.wav."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

MAIN = Path(__file__).resolve().parents[1] / "main.py"


def test_send_and_blind_receive_processes(tmp_path):
    text = "Air link trial #001!"
    tx = tmp_path / "sender" / "tx.wav"
    rx = tmp_path / "receiver" / "rx.wav"
    rx.parent.mkdir()
    subprocess.run([sys.executable, MAIN, "tx", text, tx], check=True)
    signal, rate = sf.read(tx)
    sf.write(rx, np.pad(signal * 0.25, (7153, 12030)), rate)
    run = subprocess.run([sys.executable, MAIN, "decode", rx.name],
                         cwd=rx.parent, check=True, capture_output=True)
    fields = json.loads(run.stdout)
    assert fields["text"] == text and fields["checksum_ok"]
    assert abs(fields["start_sample"] - 7153) < 96
    assert list(rx.parent.iterdir()) == [rx]
