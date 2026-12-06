"""Tk button integration, using a synthetic WAV and the real event loop."""
from time import monotonic, sleep
import tkinter as tk
import numpy as np
import pytest

from src import audio_io, gui


@pytest.fixture(scope="module")
def app():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk needs a display: {exc}")
    root.withdraw()
    try:
        yield gui.AcousticApp(root)
    finally:
        root.update_idletasks()
        root.destroy()


def click(app, label):
    app.buttons[label].invoke()
    deadline = monotonic() + 20
    while app.busy and monotonic() < deadline:
        app.root.update()
        sleep(.01)
    assert not app.busy, app.status.get()


def test_window_file_exchange_and_receive_only(app, tmp_path, monkeypatch):
    text = " GUI demo 123456789 "
    tx = tmp_path / "tx.wav"
    rx = tmp_path / "rx.wav"
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kw: str(tx))
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(rx))
    app.text.set(text)
    click(app, "生成 tx.wav")
    assert tx.is_file() and app.side.get() == "TX", app.status.get()
    audio_io.write_wav(rx, np.pad(audio_io.read_wav(tx)*.2, (5701, 3011)))
    tx.unlink()
    app.text.set("X"*20)
    click(app, "导入 WAV")
    click(app, "自动解码")
    assert text in app.result.get() and "通过" in app.result.get(), app.status.get()
    assert abs(app.start - 5701) < 96 and app.side.get() == "RX"
    assert len(app.axes[0].collections) and len(app.axes[1].lines)
    app.rx_settings.values[0].set("4FSK")
    app.rx_settings.values[1].set("5")
    click(app, "自动解码")
    assert "只改变一个因素" in app.status.get() and app.start is None


def test_missing_inputs_and_short_text(app):
    app.text.set("short")
    app.paths["RX"] = None
    click(app, "播放")
    assert "生成" in app.status.get()
    click(app, "自动解码")
    assert "导入" in app.status.get()
    app.text.set("short")
    click(app, "生成 tx.wav")
    assert "20" in app.status.get()



def test_all_seven_presets_and_device_indices(app, tmp_path, monkeypatch):
    for expected, (order, ms, coding) in {
        "Baseline": ("2FSK", "10", "无"), "A1": ("4FSK", "10", "无"),
        "A2": ("8FSK", "10", "无"), "B1": ("2FSK", "5", "无"),
        "B2": ("2FSK", "20", "无"), "C1": ("2FSK", "10", "三次重复"),
        "C2": ("2FSK", "10", "汉明 (7,4)"),
    }.items():
        for panel in (app.tx_settings, app.rx_settings):
            for var, val in zip(panel.values, (order, ms, coding)):
                var.set(val)
            assert panel.config() == expected

    app.devices["TX"].set("8 · 测试播放设备")
    app.devices["RX"].set("4 · 测试录音设备")
    calls = []
    path = tmp_path / "capture.wav"
    def capture(target, seconds, device):
        calls.append((seconds, device))
        audio_io.write_wav(target, np.zeros(480))
    monkeypatch.setattr(audio_io, "record_wav", capture)
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **kw: str(path))
    app.seconds.set("2.5")
    click(app, "录制")
    assert calls == [(2.5, 4)] and app.paths["RX"] == path
    monkeypatch.setattr(audio_io, "play_wav", lambda path, device: calls.append(device))
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(path))
    click(app, "载入 tx.wav")
    assert app.paths["TX"] == path and app.text.get() == ""
    click(app, "播放")
    assert calls[-1] == 8
