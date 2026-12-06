# 声波通信与协议设计

本项目供两人使用不同设备，通过扬声器、空气和麦克风传输一段恰好 20 字符的可打印 ASCII 文本。可以先录音，再离线解码。交付时已为 42 轮准备发送文件，真实收发仍待现场完成。首次打开 Results 中的图时，NA 表示该组尚未收齐两轮。

## 安装与启动

在项目根目录打开 PowerShell。本机已验证 Python 3.11.18，并准备了可直接使用的环境。

```powershell
$py = "$env:LOCALAPPDATA\AcousticCommunication\venv311\Scripts\python.exe"
& $py main.py gui
```

其他电脑可安装带 Tcl/Tk 的 64 位 Python 3.11，在 PowerShell 中运行以下命令。以后在同一窗口使用下文的 `& $py`。新开窗口后重新设置变量即可。

```powershell
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m pip check
& $py main.py gui
```

`main.py` 不带参数也会打开界面。`main.py --help` 显示全部命令。Tkinter 随 Python 安装。已验证的依赖和本机音频设备枚举情况见 `Results/validation/environment.json`。

## 一、基础 BFSK 通信

1. 在发送设备上输入原文，选择 2FSK、10 ms、无纠错，点击「生成 tx.wav」并选择新路径。首尾空格都计入 20 字符。已有文件可以用「载入 tx.wav」打开。
2. 在另一台设备上选择**物理麦克风**，两端分别选择对应的音频设备。接收端设为相同通信参数，设置录音时长（默认 9 s），点击「录制」并选择新文件名。开始录音约 1 s 后，由队友在发送端点击「播放」一次。播完再留至少约 1 s 的环境声。若使用外部录音机，保存为原始 48 kHz WAV，并用「导入 WAV」打开完整文件。需要预留更多配合时间时可调长录音。
3. 点击「自动解码」，查看恢复文本、XOR 结果、前导码起点（零起始采样点及秒）。可切换「发送信号」「接收信号」，查看完整时域波形和 0–6 kHz 功率谱密度，竖线标出接收包起点。立体声录音在解码时选全段能量较高的声道，归档时保留原始文件。
4. 若麦克风采不到信号，核对设备名称、系统麦克风权限、48 kHz 支持和真实扬声器输出。本机枚举时默认输入为 ToDesk 虚拟设备，物理麦克风为 Realtek 麦克风阵列。设备编号随机器和插拔变化。试录调好距离、输入增益和扬声器音量后再开始统一批次。

下面分别是两端等价的命令。发送端的 `tx.wav` 和接收端的 `rx.wav` 使用各自的当前目录。可在 `record` 和 `play` 后加 `--device 编号`。

```powershell
& $py main.py devices
# 发送端，生成文件后等待接收端开始录音
& $py main.py tx 'HELLO, ACOUSTIC 001!' tx.wav --config Baseline
# 接收端
& $py main.py record rx.wav --seconds 9
# 发送端，在录音期间执行
& $py main.py play tx.wav
# 接收端，录音完成后执行
& $py main.py decode rx.wav --config Baseline
```

`decode` 的输入仅为录音路径和约定配置。可在只有 `rx.wav` 的目录调用项目的 `main.py decode`。JSON 中的 `payload_hex` 保留收到的原始字节，`text` 中的非法 ASCII 字节以 U+FFFD 占一个字符位置。XOR 失败时仍输出文本，退出码 2 表示未得到校验通过的完整包。协议中的 XOR 不能检出所有多位错误。

**算法。** 字节序列为 AA 55、20 字节 Payload、1 字节 XOR，逐字节从最高位开始传输。前导码的 16 个符号始终占 7680 个采样点。接收器对完整录音中滑动的 480 点窗分别求 2 kHz 和 3 kHz 的正弦、余弦相关能量；按窗总能量归一化两频能量差，按已知前导码的 16 个符号加符号求均值。分段搜索先以 24 点为步长，再逐采样点细化。至少 14 个符号方向相符、平均得分至少 0.20 才接受。优先搜索可容纳整包的起点，必要时再定位被截断的前导码。每个数据符号比较全部候选载波的 I/Q 相关能量。阈值固定，强噪声、回声或录音时钟偏差可能导致失步。程序保留没有解出完整包的轮次。

## 二、参数设计与性能分析

所有音频为 48 kHz。默认发送峰值振幅 0.5 FS。下表“包长”是预制发送 WAV 的信号时长，不含接收端录到的前后静音。

| 配置 | 调制 | 数据符号 / ms | 纠错 | 包长 / s |
|---|---|---:|---|---:|
| Baseline | 2FSK | 10 | 无 | 1.84 |
| A1 | 4FSK | 10 | 无 | 1.00 |
| A2 | 8FSK | 10 | 无 | 0.72 |
| B1 | 2FSK | 5 | 无 | 1.00 |
| B2 | 2FSK | 20 | 无 | 3.52 |
| C1 | 2FSK | 10 | 三次重复 | 5.20 |
| C2 | 2FSK | 10 | 汉明 (7,4) | 3.10 |

各配置仅改变前导码之后的 168 个数据位的传输方式。2/4/8FSK 分别按 1/2/3 位一组，按 MSB 在前的整数值映射到 2–3 kHz 等距递增的载波。七种规定配置都能整组传输。C1 每位重复三次并多数投票。C2 使用偶校验，以 (p1,p2,d1,p4,d2,d3,d4) 顺序发送，用 s1+2s2+4s4 指示需翻转的位号。汉明码能纠正每组一个错位。算法、参数与帧长分别见 `src/coding.py`、`src/config.py` 和 `src/modem.py`。

### 两人完成 42 轮

1. 两台设备准备相同的项目和 Python 环境，选一台作为归档用主机。已附 `Data/<配置>/<环境>/trial_<编号>/tx.wav` 和 `send.txt`。若从源码包开始，运行 `& $py main.py prepare` 重建。相同输入可重复准备，文件不符时会提示冲突。两段固定原文依次是 `HELLO, ACOUSTIC 001!`、`Lab #2: FSK test OK!`，每轮只播放对应的一个包。
2. 在主机上编辑 `Data/study.json`，保留两段原文，填入实际收发设备、扬声器与麦克风距离（米，数字）、发送音量、输入增益、噪声设备、噪声文件或声源、噪声设备位置，以及三个环境的音量。文档中的空白项须根据现场填写。安静环境关闭额外噪声；轻度、较强环境由第三台设备在同一位置播放同一背景声，分别采用固定低、高音量。正式轮次中固定设备、距离、朝向、音量、增益和各环境的干扰条件。
3. 按七种配置 × quiet/mild/strong × trial_1/trial_2 完成收发。发送端载入当前轮预制的 WAV 并播放。接收端选正确配置并保留整段录音；接收设备不需要发送文本或发送 WAV。每次记录对应轮次，避免搞混同名文件。
4. 把收到的原始 WAV 拷贝到归档机。下面的例子把外部文件拷入 Baseline/quiet/trial_1 并盲解码。若已直接录在本轮目录的 `rx.wav`，省略 `--rx`。确认经过实际空气传播后使用 `--air`。每次归档后保存 `rx.wav`、`rec.txt`、`metadata.json`，加上预制的两个文件共五件。现场测得失败也照常归档；完整包校验失败时保留实际解码文本。已归档的轮次禁止覆盖。如需另起一批，`prepare/archive/summary` 可统一传入新的 `--data` 目录，汇总时另设 `--results`。
5. 归档后运行 `summary`。每轮状态在 `Results/trials.csv`。prepared 表示已备发送文件，awaiting_archive 表示录音已放入但还没归档，recorded 表示已正式记录。正式指标需每组收齐两轮。

```powershell
& $py main.py archive Baseline quiet 1 --rx 'D:\现场录音\第一次.wav' --air
& $py main.py summary
```

### 统计与图表

`Results/summary.csv` 按配置与环境给出 21 组统计。字符按位置比较，缺失计错，未解出包为 0 个正确字符。设两轮合计正确字符数为 C，两个发送 WAV 的时长分别为 t₁、t₂，准确率为 C/40，有效吞吐率为 8C/(t₁+t₂) bit/s。时长由文件帧数除以 48000 得到，包含前导码、校验和编码。缺测组保持空值。准确率图和吞吐率图分别为 `accuracy.png`、`throughput.png`。真实零值显示数值 0.0，NA 表示待补两轮。表中还保留正确字符数、检出次数、XOR 通过数、相对同环境 Baseline 的准确率差（百分点）和吞吐率差（bit/s）。`parameters.csv` 中的无误码吞吐率仅为理论上限。统计前会核对已归档原始四个文件的 SHA-256。改动原始记录会触发错误。

## 三、报告与提交

- `main.py`、`src/`、`tests/` 为可直接运行的程序与测试，`Code/source.zip` 是可独立解压的源码包。源码包内运行 `main.py prepare` 可重建发送材料，运行 `Demo/make_example.py` 可生成模拟 WAV。
- `report_template.docx` 是可编辑报告，按课件顺序预留实测表、图和分析位置。模板生成源见 `Code/build_report.py`。如需重新生成，可选安装 `python-docx==1.2.0` 后执行 `& $py Code/build_report.py 新模板.docx`。模板中文为宋体，西文以 Times New Roman 替代 Latin Modern Roman，数学字体为 Cambria Math。填写成员分工与 AI 辅助情况，待审核后再导出提交版。
- `Demo/SIMULATED/` 中的 WAV 是可公开复现的软件示例，生成器为 `Demo/make_example.py`。它采用固定随机种子 20261205、随机噪声和已知前后间隔。示例恢复 `HELLO, ACOUSTIC 001!`，起点 23719，XOR 通过。`Demo/software_simulation.mp4` 是 30.8 s 的软件界面演示。按 `Demo/实拍与剪辑.md` 补拍双设备真实收发，计划成片 2 分 49 秒。

```powershell
& $py -m pytest -q
& $py main.py decode Demo/SIMULATED/rx.wav
```

`Results/validation/` 保留分阶段测试及最终回归记录。测试覆盖独立载波、随机文本、随机起点、增益、未知初相位、噪声、纠错、WAV、桌面按钮和统计口径。设备驱动测试使用替身，GUI 测试需要可用桌面。实测数据只从现场收发归档产生。
