"""Tk desktop interface. Audio I/O and demodulation run off the Tk event loop."""
import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, ttk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from scipy.signal import welch

from . import audio_io as audio
from .modem import RATE, decode, modulate
from .protocol import build_packet
from .config import CONFIGS

CODE_LABEL = {"none": "无", "repeat3": "三次重复", "hamming74": "汉明 (7,4)"}
CODES = tuple(CODE_LABEL.values())
OPTIONS = {(f"{c.order}FSK", str(c.symbol_ms), CODE_LABEL[c.coding]): name
           for name, c in CONFIGS.items()}


class ParameterPanel(ttk.Frame):
    def __init__(self, parent, changed):
        super().__init__(parent)
        self.values = []
        self.changed = changed
        for col, (label, choices, default) in enumerate((
            ("调制", ("2FSK", "4FSK", "8FSK"), "2FSK"),
            ("符号时长 (ms)", ("5", "10", "20"), "10"),
            ("纠错编码", CODES, CODES[0]),
        )):
            ttk.Label(self, text=label).grid(row=0, column=col, sticky="w")
            var = tk.StringVar(self, default)
            combo = ttk.Combobox(self, textvariable=var, state="readonly", values=choices, width=11)
            combo.grid(row=1, column=col, padx=(0, 6), sticky="ew")
            self.values.append(var)
        self.name = tk.StringVar(self, "Baseline")
        ttk.Label(self, textvariable=self.name).grid(row=2, column=0, columnspan=3, sticky="w")
        for var in self.values:
            var.trace_add("write", self._update)

    def _update(self, *_):
        self.name.set(OPTIONS.get(tuple(v.get() for v in self.values), "此组合未列入实验配置"))
        self.changed()

    def config(self):
        key = tuple(v.get() for v in self.values)
        if key not in OPTIONS:
            raise ValueError("请按实验配置选择参数，每次只改变一个因素。")
        return OPTIONS[key]


class AcousticApp:
    def __init__(self, root):
        self.root = root
        root.title("声波通信与协议设计")
        root.minsize(780, 610)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        top = ttk.Frame(root, padding=(12, 10, 12, 2))
        top.grid(sticky="ew")
        for i in (0, 1):
            top.columnconfigure(i, weight=1, uniform="panels")
        tx = ttk.LabelFrame(top, text="发送端", padding=9)
        rx = ttk.LabelFrame(top, text="接收端", padding=9)
        tx.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        rx.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        self.tx_settings = ParameterPanel(tx, self.invalidate_tx)
        self.rx_settings = ParameterPanel(rx, self.invalidate_result)
        self.tx_settings.pack(anchor="w")
        self.rx_settings.pack(anchor="w")
        self.text = tk.StringVar(root)
        self.count = tk.StringVar(root, "发送文本　0 / 20")
        ttk.Label(tx, textvariable=self.count).pack(anchor="w", pady=(5, 0))
        ttk.Entry(tx, textvariable=self.text).pack(fill="x")
        self.text.trace_add("write", self.invalidate_tx)
        self.devices = {}
        for panel, side, label in ((tx, "TX", "播放设备"), (rx, "RX", "录音设备")):
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=(4, 0))
            ttk.Label(row, text=label).pack(side="left")
            var = tk.StringVar(root, "系统默认")
            combo = ttk.Combobox(row, state="readonly", textvariable=var, width=24)
            combo.configure(postcommand=lambda s=side, w=combo: self.populate_devices(s, w))
            combo.pack(side="left", fill="x", expand=True, padx=(5, 0))
            self.devices[side] = var
        self.buttons = {}
        self.paths = {"TX": None, "RX": None}
        self.files = {key: tk.StringVar(root) for key in self.paths}
        self.waves = {}
        self.start = None
        self.result = tk.StringVar(root, "等待解码")
        self.status = tk.StringVar(root, "就绪")
        self.busy = False
        self.jobs = Queue()
        self.seconds = tk.StringVar(root, "9")
        recrow = ttk.Frame(rx)
        recrow.pack(anchor="w", pady=(8, 0))
        ttk.Label(recrow, text="录音时长 (s)").pack(side="left")
        ttk.Entry(recrow, textvariable=self.seconds, width=5).pack(side="left", padx=5)

        def button(parent, text, action):
            self.buttons[text] = ttk.Button(parent, text=text, command=lambda: self.safe(action))
            self.buttons[text].pack(side="left", padx=(0, 5))

        for panel, actions, side in (
            (tx, (("生成 tx.wav", self.generate), ("载入 tx.wav", self.import_tx), ("播放", self.play)), "TX"),
            (rx, (("录制", self.record), ("导入 WAV", self.import_rx), ("自动解码", self.receive)), "RX"),
        ):
            row = ttk.Frame(panel)
            row.pack(anchor="w", pady=5)
            for label, callback in actions:
                button(row, label, callback)
            ttk.Entry(panel, textvariable=self.files[side], state="readonly").pack(fill="x")
        ttk.Label(rx, textvariable=self.result, justify="left").pack(anchor="w", pady=(4, 0))
        graph = ttk.LabelFrame(root, text="信号展示", padding=5)
        graph.grid(row=1, column=0, sticky="nsew", padx=12, pady=5)
        self.side = tk.StringVar(root, "TX")
        toggle = ttk.Frame(graph)
        toggle.pack(anchor="w")
        for label, side in (("发送信号", "TX"), ("接收信号", "RX")):
            ttk.Radiobutton(toggle, text=label, variable=self.side, value=side,
                            command=self.redraw).pack(side="left")
        self.figure = Figure(figsize=(8, 3), dpi=90, layout="constrained")
        self.axes = self.figure.subplots(1, 2)
        self.canvas = FigureCanvasTkAgg(self.figure, master=graph)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        ttk.Label(root, textvariable=self.status, padding=(13, 4), wraplength=760).grid(
            row=2, column=0, sticky="ew")
        self.redraw()

    def populate_devices(self, side, combo):
        field = "max_input_channels" if side == "RX" else "max_output_channels"
        try:
            labels = [f"{d['index']} · {d['name']}" for d in audio.list_devices() if d[field]]
            combo.configure(values=["系统默认", *labels])
        except (OSError, RuntimeError) as exc:
            combo.configure(values=["系统默认"])
            self.status.set(str(exc))

    def selected_device(self, side):
        value = self.devices[side].get()
        return None if value == "系统默认" else int(value.split(" · ", 1)[0])

    def safe(self, action):
        if self.busy:
            return
        try:
            action()
        except (ValueError, OSError, RuntimeError) as exc:
            self.status.set(str(exc))

    def invalidate_tx(self, *_):
        self.count.set(f"发送文本　{len(self.text.get())} / 20")
        self.paths["TX"] = None
        self.files["TX"].set("")
        self.waves.pop("TX", None)
        if self.side.get() == "TX":
            self.redraw()

    def invalidate_result(self):
        self.result.set("等待解码")
        self.start = None
        if self.side.get() == "RX":
            self.redraw()

    def run(self, status, work, done):
        self.status.set(status)
        self.busy = True
        for button in self.buttons.values():
            button.state(["disabled"])

        def worker():
            try:
                self.jobs.put((True, work()))
            except Exception as exc:
                self.jobs.put((False, exc))

        def poll():
            try:
                ok, value = self.jobs.get_nowait()
            except Empty:
                self.root.after(30, poll)
                return
            self.busy = False
            for button in self.buttons.values():
                button.state(["!disabled"])
            if ok:
                done(value)
            else:
                self.status.set(str(value))

        Thread(target=worker, daemon=True).start()
        self.root.after(30, poll)

    def load(self, side, path, samples):
        self.paths[side] = path
        self.files[side].set(str(path))
        self.waves[side] = samples
        if side == "RX":
            self.result.set("等待解码")
            self.start = None
        self.side.set(side)
        self.redraw()
        self.status.set(f"{path.name}　{len(samples) / RATE:.3f} s　48 kHz")

    def generate(self):
        text = self.text.get()
        config = self.tx_settings.config()
        build_packet(text)
        name = filedialog.asksaveasfilename(parent=self.root, initialfile="tx.wav",
                                            defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if name:
            path = Path(name)
            def generate_file():
                audio.write_wav(path, modulate(text, config))
                return audio.read_wav(path)
            def generated(samples):
                if self.text.get() == text and self.tx_settings.name.get() == config:
                    self.load("TX", path, samples)
                else:
                    self.status.set(f"已保存 {path.name}。输入已变更，请重新生成。")
            self.run("正在生成发送音频…", generate_file, generated)

    def import_tx(self):
        name = filedialog.askopenfilename(parent=self.root, filetypes=[("WAV", "*.wav")])
        if name:
            path = Path(name)
            def show(samples):
                self.text.set("")
                self.load("TX", path, samples)
                self.status.set(f"已载入 {path.name}（{len(samples)/RATE:.3f} s），播放将使用所选文件。")
            self.run("正在载入发送音频…", lambda: audio.read_wav(path), show)

    def play(self):
        path = self.paths["TX"]
        if path is None:
            raise ValueError("请先生成发送音频。")
        device = self.selected_device("TX")
        self.run("正在播放…", lambda: audio.play_wav(path, device=device),
                 lambda _: self.status.set("播放完毕"))

    def import_rx(self):
        name = filedialog.askopenfilename(parent=self.root, filetypes=[("WAV", "*.wav")])
        if name:
            path = Path(name)
            self.run("正在读取完整录音…", lambda: audio.read_wav(path),
                     lambda x: self.load("RX", path, x))

    def record(self):
        seconds = float(self.seconds.get())
        if not np.isfinite(seconds) or seconds <= 0:
            raise ValueError("录音时长必须为正数。")
        name = filedialog.asksaveasfilename(parent=self.root, initialfile="rx.wav",
                                            defaultextension=".wav", filetypes=[("WAV", "*.wav")])
        if name:
            path = Path(name)
            device = self.selected_device("RX")
            def capture():
                audio.record_wav(path, seconds, device=device)
                return audio.read_wav(path)
            self.run(f"正在录音（{seconds:g} s），请用另一台设备播放。", capture,
                     lambda x: self.load("RX", path, x))

    def receive(self):
        path = self.paths["RX"]
        if path is None:
            raise ValueError("请录制或导入接收音频。")
        config = self.rx_settings.config()
        self.invalidate_result()
        def show(result):
            if self.rx_settings.name.get() != config:
                self.status.set("接收参数已变更，请重新解码。")
                return
            self.start = result.start_sample
            start = "未检出" if self.start is None else f"{self.start} 点（{self.start / RATE:.5f} s）"
            # 引号保留首尾空格；转义控制字符，保持错误字节所在位置可辨。
            text = json.dumps(result.text, ensure_ascii=False) if result.detected else "—"
            check = {True: "通过", False: "失败", None: "未计算"}[result.checksum_ok]
            self.result.set(f"恢复文本　{text}\nXOR　{check}　　起点　{start}")
            self.status.set(result.reason or f"{config} 解码完成")
            self.side.set("RX")
            self.redraw()
        self.run("正在搜索前导码并解调…", lambda: decode(audio.read_wav(path), config), show)

    def redraw(self):
        side = self.side.get()
        data = self.waves.get(side)
        wave, spectrum = self.axes
        for ax in self.axes:
            ax.clear()
            ax.grid(alpha=.2)
        wave.set(xlabel="Time (s)", ylabel="Amplitude (FS)")
        spectrum.set(xlabel="Frequency (kHz)", ylabel="PSD (dBFS/Hz)", xlim=(0, 6))
        if data is not None:
            n = len(data)
            if n <= 2000:
                wave.plot(np.arange(n)/RATE, data, lw=.7)
            else:
                edges = np.arange(0, n, int(np.ceil(n/1200)))
                wave.fill_between(edges/RATE, np.minimum.reduceat(data, edges),
                                  np.maximum.reduceat(data, edges), color="#285675", lw=.4)
            wave.set_xlim(0, max(n, 2)/RATE)
            if side == "RX" and self.start is not None:
                wave.axvline(self.start/RATE, color="#ab411e", lw=1)
            f, power = welch(data, fs=RATE, nperseg=min(4096, n))
            spectrum.plot(f/1000, 10*np.log10(np.maximum(power, 1e-16)), lw=.8)
        self.canvas.draw_idle()


def launch():
    root = tk.Tk()
    AcousticApp(root)
    root.mainloop()
