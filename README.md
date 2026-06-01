# Music Visualization

这是一个用于音频录制、播放、频谱分析和音高可视化的 Python 项目。项目主要面向乐音/人声分析：实时显示频谱峰值、音名、音分偏差，并可把音频提取成 CSV 后进行人工修正。

## 功能概览

- 实时监听输入设备，显示频谱曲线、峰值、音名和音分偏差。
- 支持录音，并可选择额外保存降噪后的音频文件。
- 支持加载音频文件播放，并同步做实时可视化。
- 支持在文件模式下选择时间段，统计 H1/H2/H3 泛音峰值的平均频率、标准差、样本数、比例和音分偏差。
- 支持从音频中提取音高和响度数据到 CSV。
- 支持在离线播放器中分段播放音频，并框选修正 CSV 音高数据。

## 项目结构

```text
audio_analyse/
  qapp.py                         主可视化程序入口
  audio_processor.py              实时音频输入和文件播放处理
  control_panel.py                PyQt 控制面板
  config.py                       采样率、FFT、图层参数等配置
  peak_detector.py                频谱峰值检测
  pitch_utils.py                  频率、音名、音分转换
  visualizer/
    mpl_canvas.py                 Matplotlib 画布和渲染调度
    spectrum_curve_layer.py       频谱曲线图层
    peak_layer.py                 峰值、音名、音分偏差图层
    melody_layer.py               旋律轨迹图层

audio_player.py                   离线音频/CSV 修正工具
extract_music_info.py             从音频提取 pitch/loudness 到 CSV
audio_analyse/intonation_graph_fit.py
                                  基于两音 pair interval 的音准图模型拟合脚本
music_info_preview.py             CSV 数据预览
wav_generator.py                  生成测试扫频音频
alt_data.py                       CSV 列名格式转换脚本
```

## 依赖

项目当前没有依赖清单文件。根据代码 import，主要依赖包括：

```text
PyQt5
numpy
pandas
matplotlib
librosa
scipy
sounddevice
soundfile
noisereduce
pydub
tqdm
```

`pydub` 通常还需要本机安装 `ffmpeg`。

## 运行方式

实时录音/监听模式：

```bash
python audio_analyse/qapp.py
```

打开音频文件并播放分析：

```bash
python audio_analyse/qapp.py path/to/audio.wav
```

加载音频文件后，左侧频谱区域上方会显示整段波形，波形下方会显示文件频谱图。默认频谱图频率范围为 `250-1300 Hz`，可在 `SPECTROGRAM_PARAMS` 中调整。可以在右侧控制面板设置 `Start` / `End` 时间段，也可以直接在波形图或文件频谱图上按住并拖动选择分析区间，图中会高亮当前选区。点击 `Analyze harmonics` 后，该功能会直接扫描所选区间对应的音频块，统计接近 `1:2:3` 的 H1/H2/H3 峰值频率，不需要先完整播放该区间。

如果已经显示过分析结果，之后又通过输入框或波形拖拽修改了分析区间，`Analyze harmonics` 按钮会变成提示色，表示当前表格结果已经和选区不一致，需要重新计算。

文件播放模式下可以勾选 `Mute playback`。静音时播放进度和实时分析仍会继续推进，但不会向输出设备播放声音。

分析完成后可以点击 `Copy results`，将当前结果表以制表符分隔的表格数据复制到剪贴板，方便粘贴到 Numbers、Excel 或其他表格工具中。

结果表字段含义：

- `Mean Hz`: 该泛音峰值的平均频率。
- `Std Hz`: 频率标准差，越小说明该泛音越稳定。
- `N`: 参与统计的样本数。
- `Ratio`: 相对 H1 的频率比例。
- `Dev`: 相对理想 `1:2:3` 比例的音分偏差。该值基于完整精度的平均频率计算，表格中保留两位小数。

离线音频和 CSV 修正工具：

```bash
python audio_player.py
```

注意：`audio_player.py` 当前硬编码使用 `250218秋宵吟干音.wav` 和 `qxy.csv`，需要修改文件底部的参数或后续改造成命令行参数。

从音频提取音高和响度：

```bash
python extract_music_info.py
```

注意：`extract_music_info.py` 当前也硬编码了输入音频和输出 CSV 路径。

自动批量测量测试音频中的稳定单音：

```bash
python audio_analyse/auto_pitch_analysis.py path/to/audio_dir
```

该脚本不会启动 UI。它会按文件名顺序遍历目录中的音频文件，并根据接近无声的长静音段把一个文件切分成一个或多个 sample，再自动识别每个 sample 里的稳定单音片段。默认取每个片段中间 `50%` 的时间范围做泛音分析，并在该目录下生成 `auto_pitch_analysis.xlsx`。结果表第一列为 `sample_name`：如果一个音频文件只有一个有效 sample，则使用无后缀文件名；如果有多个 sample，则使用 `文件名_序号`。

相邻音的默认分段阈值为 `40` 音分。常用参数：

```bash
python audio_analyse/auto_pitch_analysis.py path/to/audio_dir --middle-ratio 0.5 --pitch-change-cents 40 --sample-silence-db -55 --sample-min-silence 0.2
```

基于批量测量结果拟合各音相对 A4 的音准偏差：

```bash
python audio_analyse/intonation_graph_fit.py --input path/to/auto_pitch_analysis.xlsx
```

该脚本读取 `sample_name`、`note`、`h1_mean_hz`、`note_name` 四列。它会把每个两音交替 sample 汇总为一条 pair observation，再把同一 unordered pair 的多个 sample 汇总为一条 pair edge，并以 `A4=0` 为 anchor 做加权最小二乘估计。默认输出为输入文件同目录下的 `intonation_fit.xlsx`，包含 `note_offsets`、`pair_observations`、`pair_summary`、`rejected_files`、`diagnostics` 五个 sheet。`note_offsets` 会包含每个音的标准误和 95% 置信区间；`pair_summary` 会标记高模型误差、样本数偏低和起始顺序不均衡的 pair。旧版 `file_name` 列仍可作为兼容输入。

## CSV 格式注意

当前代码里存在两种 CSV 列名格式：

- `audio_player.py` 期望：`Time (s), Pitch (Hz), Loudness (dB)`
- `extract_music_info.py` 当前输出：`Name, Time_s, Pitch_Hz, Loudness_dB`

如果重新运行提取脚本后直接用 `audio_player.py` 打开，可能会因为列名不一致而报错。建议后续统一 CSV schema。

## Git 忽略规则

仓库会忽略：

- Python 缓存文件
- macOS 系统文件，例如 `.DS_Store` 和 AppleDouble `._*`
- 生成的 `.wav`、`.mp3`、`.ogg` 和 `.csv` 数据文件

音频和 CSV 数据文件通常体积较大，默认不纳入版本管理。

## 已知改进点

- 增加 `requirements.txt` 或 `pyproject.toml`。
- 把硬编码音频/CSV 路径改为命令行参数。
- 统一 CSV 列名格式。
- 为核心音高转换和峰值检测逻辑补充最小测试。
