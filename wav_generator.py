import numpy as np
import wave

# 参数配置部分
base_freq = 150        # 基础频率（Hz）
delta_f = 100          # 每阶段频率递增量（Hz）
duration_per_step = 2# 每个频率持续时间（秒）
total_duration = 20     # 总持续时间（秒）
sample_rate = 44100    # 采样率（Hz）
amplitude = 0.5        # 振幅（0.0到1.0）
fade_in = 0.1          # 淡入时间（秒）
fade_out = 0.1         # 淡出时间（秒）
output_file = "frequency_sweep.wav"  # 输出文件名

# 生成时间序列
num_samples = int(sample_rate * total_duration)
t = np.arange(num_samples) / sample_rate

# 计算频率变化阶梯
steps = np.floor(t / duration_per_step).astype(int)
current_freqs = base_freq + steps * delta_f

# 生成相位连续的正弦波
phase = np.cumsum(2 * np.pi * current_freqs / sample_rate)
waveform = amplitude * np.sin(phase)

# 创建淡入淡出窗口
fade_in_samples = min(int(fade_in * sample_rate), num_samples)
fade_out_samples = min(int(fade_out * sample_rate), num_samples)

window = np.ones(num_samples)
if fade_in_samples > 0:
    window[:fade_in_samples] = np.linspace(0, 1, fade_in_samples)
if fade_out_samples > 0:
    window[-fade_out_samples:] = np.linspace(1, 0, fade_out_samples)

# 应用振幅曲线
waveform *= window

# 转换为16位PCM格式
pcm_data = np.int16(waveform * 32767)

# 写入WAV文件
with wave.open(output_file, 'wb') as wav_file:
    wav_file.setnchannels(1)
    wav_file.setsampwidth(2)
    wav_file.setframerate(sample_rate)
    wav_file.writeframes(pcm_data.tobytes())

print(f"成功生成扫频音频：{output_file}")