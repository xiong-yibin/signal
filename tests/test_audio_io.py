"""WAV integration uses synthetic signals. Audio device calls in these tests are mocked."""
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from src import audio_io as audio
from src.modem import decode, modulate

RATE = 48_000


def test_isolated_wav_receiver_preserves_silence_and_decodes(tmp_path):
    text = "Air link trial #001!"
    tx = modulate(text)
    received = np.pad(tx * 0.24, (3371, 7313))
    rx = tmp_path / "rx.wav"
    audio.write_wav(rx, received)
    assert sf.info(rx).subtype == "PCM_16" and sf.info(rx).samplerate == RATE
    samples = audio.read_wav(rx)
    assert np.max(abs(samples - received)) < 1 / 32768
    assert np.all(samples[:3371] == 0) and np.all(samples[-7313:] == 0)
    result = decode(samples)
    assert result.text == text and result.checksum_ok
    assert abs(result.start_sample - 3371) < 96
    assert list(tmp_path.iterdir()) == [rx]


def test_stereo_microphone_channel(tmp_path):
    path = tmp_path / "stereo.wav"
    signal = np.sin(np.arange(800) / 12) / 3
    sf.write(path, np.stack([-0.1 * signal, signal], axis=1), RATE, subtype="FLOAT")
    np.testing.assert_allclose(audio.read_wav(path), signal, atol=2e-8)


def test_protect_existing_recordings_and_validate_format(tmp_path):
    path = tmp_path / "occupied.wav"
    path.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        audio.write_wav(path, np.zeros(200))
    with pytest.raises(FileExistsError):
        audio.record_wav(path, 1)
    assert path.read_bytes() == b"keep"
    sf.write(tmp_path / "wrong.wav", np.zeros(200), 44100)
    with pytest.raises(ValueError, match="44100"):
        audio.read_wav(tmp_path / "wrong.wav")
    with pytest.raises(ValueError):
        audio.write_wav(tmp_path / "invalid.wav", [0, 1.2])


def test_blocking_device_flow_with_fake_driver(tmp_path, monkeypatch):
    calls = []
    x = np.linspace(-0.6, 0.6, 480, dtype="float32")

    def record(frames, **options):
        assert frames == 480 and options == dict(samplerate=RATE, channels=1, dtype="float32", device=8)
        calls.append("rec")
        return x[:, None]

    def play(samples, **options):
        assert options == dict(samplerate=RATE, device=3)
        np.testing.assert_allclose(samples, x, atol=1 / 32768)
        calls.append("play")

    fake = SimpleNamespace(rec=record, play=play, wait=lambda: calls.append("wait"),
                           PortAudioError=RuntimeError)
    monkeypatch.setattr(audio, "_sounddevice", lambda: fake)
    path = tmp_path / "rx.wav"
    audio.record_wav(path, .01, device=8)
    audio.play_wav(path, device=3)
    assert calls == ["rec", "wait", "play", "wait"]


def test_device_failure_has_no_empty_recording(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("Device unavailable")
    fake = SimpleNamespace(PortAudioError=RuntimeError, rec=unavailable)
    monkeypatch.setattr(audio, "_sounddevice", lambda: fake)
    path = tmp_path / "rx.wav"
    with pytest.raises(RuntimeError, match="48000"):
        audio.record_wav(path, 1)
    assert not path.exists()
