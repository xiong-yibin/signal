"""声波通信课程实验命令行与桌面入口。"""
import argparse
import json
from pathlib import Path
import sys
from src.modem import BASELINE, RATE, decode, modulate


def reception_fields(result):
    return dict(detected=result.detected, start_sample=result.start_sample,
                start_seconds=None if result.start_sample is None else result.start_sample / RATE,
                text=result.text, payload_hex=result.payload.hex(), checksum_ok=result.checksum_ok,
                sync_score=round(result.score, 5), reason=result.reason)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="cmd")
    tx = subs.add_parser("tx", help="生成单包 WAV")
    tx.add_argument("text")
    tx.add_argument("wav", type=Path)
    rx = subs.add_parser("decode", help="独立解码完整录音")
    rx.add_argument("wav", type=Path)
    for sub in (tx, rx):
        sub.add_argument("--config", default=BASELINE)
    play = subs.add_parser("play", help="播放 WAV")
    play.add_argument("wav", type=Path)
    rec = subs.add_parser("record", help="定长录音，保留前后静音")
    rec.add_argument("wav", type=Path)
    rec.add_argument("--seconds", type=float, default=9)
    for sub in (play, rec):
        sub.add_argument("--device", type=int, default=None)
    subs.add_parser("devices", help="列出音频设备编号")
    subs.add_parser("gui", help="启动桌面界面")
    data = Path(__file__).resolve().parent / "Data"
    results = data.parent / "Results"
    prep = subs.add_parser("prepare", help="准备 42 轮的发送文件和现场条件表")
    finish = subs.add_parser("archive", help="归档一次真实收发")
    summary = subs.add_parser("summary", help="核对原始文件并生成统计表和图")
    for sub in (prep, finish, summary):
        sub.add_argument("--data", type=Path, default=data)
    finish.add_argument("config")
    finish.add_argument("environment", choices=("quiet","mild","strong"))
    finish.add_argument("trial", type=int, choices=(1,2))
    finish.add_argument("--rx", type=Path, help="外部录音路径，默认本轮 rx.wav")
    finish.add_argument("--air", action="store_true", help="确认该录音来自实际跨设备空气传播")
    summary.add_argument("--results", type=Path, default=results)
    args = parser.parse_args(argv)
    from src import audio_io
    if args.cmd in (None, "gui"):
        from src.gui import launch
        launch()
    elif args.cmd == "tx":
        wave = modulate(args.text, args.config)
        audio_io.write_wav(args.wav, wave)
        print(f"{args.wav}   {len(wave)} samples   {len(wave)/RATE:.3f} s")
    elif args.cmd == "decode":
        result = decode(audio_io.read_wav(args.wav), args.config)
        print(json.dumps(reception_fields(result), ensure_ascii=True, indent=2))
        return 0 if result.checksum_ok else 2
    elif args.cmd == "play":
        audio_io.play_wav(args.wav, args.device)
    elif args.cmd == "record":
        audio_io.record_wav(args.wav, args.seconds, args.device)
    elif args.cmd == "prepare":
        from src.experiment import prepare
        prepare(args.data)
        print(f"已准备 42 轮发送文件。请核对 {args.data / 'study.json'} 中的现场条件。")
    elif args.cmd == "archive":
        from src.experiment import archive
        record = archive(args.data, args.config, args.environment, args.trial, args.rx, air=args.air)
        print(json.dumps(record, ensure_ascii=True, indent=2))
    elif args.cmd == "summary":
        from src.statistics import summarize
        summarize(args.data, args.results)
        print(f"统计图表已保存至 {args.results}")
    elif args.cmd == "devices":
        import sounddevice as sd
        print(sd.query_devices())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(str(exc))
