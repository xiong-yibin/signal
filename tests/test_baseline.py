"""Software tests only. Reference packets and carrier waveforms are independent of src."""
from functools import reduce
from operator import xor

import numpy as np
import pytest

from src.modem import decode, modulate
from src.protocol import build_packet, parse_packet, xor_checksum


TEXT = " A!b~0123456789xyz? "
RATE = 48000
SAMPLES = 480


def reference_packet(text):
    payload = text.encode("ascii")
    return bytes.fromhex("aa55") + payload + bytes([reduce(xor, payload, 0)])


def reference_signal(packet, rng, amplitude):
    bits = np.unpackbits(np.frombuffer(packet, dtype="u1"), bitorder="big")
    frequencies = np.where(bits == 0, 2000.0, 3000.0)
    time = np.arange(SAMPLES) / RATE
    # Independent phase per symbol exercises the receiver's I/Q detector.
    phase = rng.uniform(-np.pi, np.pi, size=(len(bits), 1))
    return (amplitude * np.sin(2 * np.pi * frequencies[:, None] * time + phase)).ravel()


def test_frame_layout_and_text_preserve_spaces():
    assert len(TEXT) == 20
    packet = build_packet(TEXT)
    assert packet == reference_packet(TEXT)
    message = parse_packet(packet)
    assert message.checksum_ok and message.text == TEXT
    assert message.payload == TEXT.encode("ascii")
    assert xor_checksum(bytes.fromhex("f0 0f 01")) == 0xfe


@pytest.mark.parametrize("invalid", ["a" * 19, "b" * 21, "声" * 20,
                                     "a" * 19 + "\n", "x" * 19 + "\x7f"])
def test_reject_invalid_tx(invalid):
    with pytest.raises(ValueError):
        build_packet(invalid)


def test_failed_xor_still_yields_received_data():
    packet = bytearray(reference_packet(TEXT))
    packet[3] ^= 1  # 'A' -> '@': preserve the actually received ASCII character.
    parsed = parse_packet(bytes(packet))
    assert not parsed.checksum_ok
    assert parsed.text == TEXT[:1] + "@" + TEXT[2:]
    signal = reference_signal(packet, np.random.default_rng(28), 0.32)
    result = decode(np.pad(signal, (2017, 971)))
    assert result.detected and not result.checksum_ok
    assert result.payload == bytes(packet[2:22]) and result.text == parsed.text


def test_transmitted_symbol_frequencies_and_length():
    wav = modulate(TEXT, amplitude=0.4)
    assert wav.shape == (184 * SAMPLES,)
    assert np.isfinite(wav).all() and np.max(np.abs(wav)) <= 0.40001
    blocks = wav.reshape(-1, SAMPLES)
    # Test oracle uses exact-bin DFT (20 and 30 cycles per baseline symbol).
    bins = np.abs(np.fft.rfft(blocks))[:, [20, 30]]
    wire = np.packbits(bins.argmax(axis=1).astype(np.uint8), bitorder="big")
    assert wire.tobytes() == reference_packet(TEXT)


@pytest.mark.parametrize("seed,amplitude,snr_db", [(2, 0.62, 22), (818, 0.048, 6),
                                                    (990, 0.2, 0)])
def test_independent_noisy_transmitter(seed, amplitude, snr_db):
    rng = np.random.default_rng(seed)
    expected = bytes(rng.integers(32, 127, size=20, dtype=np.uint8)).decode("ascii")
    prefix, suffix = rng.integers(831, RATE, size=2)
    signal = reference_signal(reference_packet(expected), rng, amplitude)
    capture = np.pad(signal, (prefix, suffix))
    noise_std = amplitude / np.sqrt(2 * 10 ** (snr_db / 10))
    capture += rng.normal(0, noise_std, size=capture.size)
    result = decode(capture)
    assert result.detected and result.checksum_ok
    assert result.text == expected
    assert abs(result.start_sample - prefix) <= SAMPLES // 5


def test_receiver_rejects_no_packet():
    rng = np.random.default_rng(906)
    for capture in (np.zeros(3 * RATE), rng.normal(0, 0.1, size=3 * RATE),
                    0.3 * np.sin(np.arange(3 * RATE) * 2 * np.pi * 2000 / RATE)):
        result = decode(capture)
        assert not result.detected
        assert result.text == ""
