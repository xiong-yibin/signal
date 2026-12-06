from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    order: int
    symbol_ms: int
    coding: str

    @property
    def bits_per_symbol(self):
        return self.order.bit_length() - 1

    @property
    def samples_per_symbol(self):
        return self.symbol_ms * 48

    @property
    def data_bits(self):
        return {"none": 168, "repeat3": 504, "hamming74": 294}[self.coding]

    @property
    def frame_samples(self):
        symbols = (self.data_bits + self.bits_per_symbol - 1) // self.bits_per_symbol
        return 16 * 480 + symbols * self.samples_per_symbol


CONFIGS = {
    "Baseline": Config(2, 10, "none"),
    "A1": Config(4, 10, "none"),
    "A2": Config(8, 10, "none"),
    "B1": Config(2, 5, "none"),
    "B2": Config(2, 20, "none"),
    "C1": Config(2, 10, "repeat3"),
    "C2": Config(2, 10, "hamming74"),
}


def get_config(name):
    if name not in CONFIGS:
        raise ValueError(f"未知配置 {name}，可选 {', '.join(CONFIGS)}")
    return CONFIGS[name]
