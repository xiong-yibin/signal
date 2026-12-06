from dataclasses import dataclass
from functools import reduce
from operator import xor

PREAMBLE = bytes.fromhex("AA 55")
PAYLOAD_SIZE = 20


@dataclass(frozen=True)
class Packet:
    payload: bytes
    text: str
    checksum_ok: bool


def xor_checksum(data: bytes) -> int:
    return reduce(xor, data, 0)


def build_packet(text: str) -> bytes:
    if len(text) != PAYLOAD_SIZE or any(not 32 <= ord(c) <= 126 for c in text):
        raise ValueError("请输入恰好 20 个可打印 ASCII 字符（含空格）。")
    payload = text.encode("ascii")
    return PREAMBLE + payload + bytes([xor_checksum(payload)])


def parse_packet(packet: bytes) -> Packet:
    if len(packet) != 23 or not packet.startswith(PREAMBLE):
        raise ValueError("数据包长度或前导码错误。")
    payload = packet[2:-1]
    # 每个非法 ASCII 字节各占一个字符位置，原始值另存于 payload。
    return Packet(payload, payload.decode("ascii", "replace"),
                  xor_checksum(payload) == packet[-1])
