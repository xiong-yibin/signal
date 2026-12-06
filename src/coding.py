import numpy as np


def _bits(bits):
    v = np.asarray(bits)
    if v.ndim != 1 or not np.all((v == 0) | (v == 1)):
        raise ValueError("需要一维 0/1 比特数组。")
    return v.astype(np.uint8)


def encode_bits(bits, coding):
    v = _bits(bits)
    if coding == "none":
        return v
    if coding == "repeat3":
        return np.repeat(v, 3)
    if coding != "hamming74" or len(v) % 4:
        raise ValueError("未知编码或汉明码输入长度不是 4 的倍数。")
    d1, d2, d3, d4 = v.reshape(-1, 4).T
    p1, p2, p4 = d1 ^ d2 ^ d4, d1 ^ d3 ^ d4, d2 ^ d3 ^ d4
    return np.column_stack((p1, p2, d1, p4, d2, d3, d4)).ravel()


def decode_bits(bits, coding):
    v = _bits(bits)
    if coding == "none":
        return v
    if coding == "repeat3":
        return (v.reshape(-1, 3).sum(axis=1) >= 2).astype(np.uint8)
    if coding != "hamming74" or len(v) % 7:
        raise ValueError("未知编码或汉明码输入长度不是 7 的倍数。")
    words = v.reshape(-1, 7)
    p1, p2, d1, p4, d2, d3, d4 = words.T
    s1 = p1 ^ d1 ^ d2 ^ d4
    s2 = p2 ^ d1 ^ d3 ^ d4
    s4 = p4 ^ d2 ^ d3 ^ d4
    # 综合校验值使用 1 起始位号；多比特错误可能误纠正。
    syndrome = s1 + 2*s2 + 4*s4
    rows = np.flatnonzero(syndrome)
    words[rows, syndrome[rows]-1] ^= 1
    return words[:, [2, 4, 5, 6]].ravel()
