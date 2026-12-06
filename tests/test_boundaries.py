import numpy as np
from src.modem import decode, modulate


def test_sync_across_search_chunks_without_trailing_silence():
    wave = modulate(" "*20)
    result = decode(np.pad(wave, (47999, 0)))
    assert result.start_sample == 47999 and result.checksum_ok
    partial = decode(np.pad(wave[:-480], (47999, 0)))
    assert not partial.detected and partial.text == ""
