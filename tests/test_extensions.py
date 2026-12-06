"""课程协议的扩展测试。模拟波形和参考字使用固定种子，不生成实测数据。"""
from functools import reduce
from operator import xor

import numpy as np
import pytest

from src.coding import decode_bits, encode_bits
from src.modem import decode, modulate


CASES = {   # (M, samples/symbol, total packet samples) from the wire specification
    "Baseline": (2, 480, 88320), "A1": (4, 480, 48000), "A2": (8, 480, 34560),
    "B1": (2, 240, 48000), "B2": (2, 960, 168960),
    "C1": (2, 480, 249600), "C2": (2, 480, 148800),
}
RATE = 48_000
DATA_START = 16 * 480
EXAMPLE = "Acoustic#test-012345"


def test_hamming_wire_order_and_all_single_errors():
    all_nibbles = np.arange(16, dtype=np.uint8)
    data = np.unpackbits(all_nibbles[:, None], axis=1)[:, 4:]
    words = encode_bits(data.ravel(), "hamming74").reshape(-1, 7)
    np.testing.assert_array_equal(words[11], [0, 1, 1, 0, 0, 1, 1])
    np.testing.assert_array_equal(words[2], [0, 1, 0, 1, 0, 1, 0])
    for pos in range(7):
        noisy = words.copy()
        noisy[:, pos] ^= 1
        np.testing.assert_array_equal(decode_bits(noisy.ravel(), "hamming74"), data.ravel())


def test_triplet_wire_order_and_majority_vote():
    bits = np.array([1, 0, 0, 1], dtype=np.uint8)
    coded = encode_bits(bits, "repeat3")
    expected = np.array([1, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 1])
    np.testing.assert_array_equal(coded, expected)
    for pos in range(3):
        noisy = coded.copy()
        noisy[pos::3] ^= 1
        np.testing.assert_array_equal(decode_bits(noisy, "repeat3"), bits)


def measured_frequencies(samples, n):
    # Independent TX oracle: zero-pad each symbol's spectrum to a 5 Hz frequency grid.
    blocks = samples.reshape(-1, n)
    spectrum = np.abs(np.fft.rfft(blocks * np.hanning(n), n=9600))
    return spectrum.argmax(axis=1) * 5


@pytest.mark.parametrize("name", CASES)
def test_physical_frame_duration_and_wire_frequencies(name):
    m, n, expected_count = CASES[name]
    audio = modulate(EXAMPLE, name)
    assert audio.shape == (expected_count,)
    header = np.unpackbits(np.array([0xaa, 0x55], dtype=np.uint8))
    np.testing.assert_allclose(measured_frequencies(audio[:DATA_START], 480),
                               2000 + 1000 * header.astype(int), atol=5)
    payload = EXAMPLE.encode("ascii")
    wire = np.unpackbits(np.frombuffer(payload + bytes([reduce(xor, payload)]), dtype=np.uint8))
    if name == "C1":
        wire = np.repeat(wire, 3)
    elif name == "C2":
        d1, d2, d3, d4 = wire.reshape(-1, 4).T
        wire = np.column_stack([d1 ^ d2 ^ d4, d1 ^ d3 ^ d4, d1,
                                d2 ^ d3 ^ d4, d2, d3, d4]).ravel()
    width = m.bit_length() - 1
    indices = wire.reshape(-1, width) @ (2 ** np.arange(width - 1, -1, -1))
    expected_hz = 2000 + 1000 * indices / (m - 1)
    np.testing.assert_allclose(measured_frequencies(audio[DATA_START:], n), expected_hz, atol=5)


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("seed,snr_db", [(203, None), (919, None), (327, 3), (125, 9)])
def test_simulated_end_to_end_with_random_alignment(name, seed, snr_db):
    rng = np.random.default_rng(seed)
    payload = bytes(rng.integers(32, 127, size=20, dtype=np.uint8)).decode("ascii")
    amp = rng.uniform(0.04, 0.7)
    x = modulate(payload, name, amplitude=amp)
    prefix, suffix = rng.integers(500, 28000, 2)
    capture = np.pad(x, (prefix, suffix))
    if snr_db is not None:
        noise_sigma = np.sqrt(np.mean(x * x) / 10 ** (snr_db / 10))
        capture += rng.normal(0, noise_sigma, capture.size)
    result = decode(capture, name)
    assert result.detected and result.checksum_ok
    assert result.text == payload and abs(result.start_sample - prefix) < 96


@pytest.mark.parametrize("name,width", [("C1", 3), ("C2", 7)])
def test_fec_repairs_inverted_carrier_in_every_codeword(name, width):
    x = modulate(EXAMPLE, name)
    symbols = x[DATA_START:].reshape(-1, 480)
    corrupted = np.arange(0, len(symbols), width) + np.arange(len(symbols) // width) % width
    current_hz = measured_frequencies(symbols[corrupted], 480)
    opposite_hz = np.where(current_hz > 2500, 2000, 3000)
    symbols[corrupted] = .5 * np.sin(2 * np.pi * opposite_hz[:, None] * np.arange(480) / RATE)
    received = decode(np.pad(x, (1733, 1059)), name)
    assert received.detected and received.checksum_ok and received.text == EXAMPLE
