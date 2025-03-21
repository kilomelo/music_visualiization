# config.py - 存放所有配置参数和常量
import numpy as np

# 音频设备参数
# 设备状态检测间隔（单位：秒），控制检查音频设备插拔的频率
DEVICE_CHECK_INTERVAL = 2
# 音频采样率（单位：Hz），标准CD音质采样率
SAMPLE_RATE = 44100
# 音频块大小（单位：采样点数），影响实时处理的延迟和计算效率
CHUNK_SIZE = 4096
# FFT窗口长度（单位：采样点数），决定频率分辨率（越大分辨率越高）
N_FFT = 4096
# 分贝转换参考值，用于librosa.amplitude_to_db()计算相对dB值
REF_VALUE = 1.0

# 频谱显示参数
FREQ_RANGE = (200, 4000)    # 频率显示范围(Hz)
AMPLITUDE_RANGE = (-60, 60) # 幅度显示范围(dB)

# 可视化参数
USE_SMOOTHED_CURVE = False   # 使用平滑曲线显示
USE_SMOOTHED_FOR_PEAKS = True # 使用平滑数据检测峰值
COLORS = {
    'spectrum': 'darkorange',
    'peaks': 'darkred',
    'hint_text': 'darkred',
    'cents_above': 'red',
    'cents_below': 'cyan',
}

# 峰值检测参数
PEAK_PARAMS = {
    'prominence': 5.0,          # 峰值最小突出度（单位：dB），用于排除微小波动
    'height': -40.0,            # 峰值最小高度（单位：dB），绝对幅度阈值
    'distance': 80.0,           # 峰值间最小间距（单位：插值后数组的索引数），防止邻近假峰
    'min_db': -30,              # 显示标注的最小分贝值，高于此值才会显示文字标注
    'min_freq': 100.0,          # 检测的最低频率（Hz）
    'max_freq': 4000.0,         # 检测的最高频率（Hz） 
    'volume_threshold': -45.0,  # 音量阈值（单位：dB），低于此值不显示峰值
    'dynamic_threshold': 0.65,  # 动态阈值参数 (0.7即70%)
    'db_offset': 60,            # 分贝值偏移量，用于峰值筛选
    'num': 5,                   # 显示的峰值数量
    'text_fontsize': 12,        # 文字大小
    'text_x_offset': 0.02,      # 文本水平偏移比例（基于对数坐标），控制文字与竖线间距
    'text_y_offset': 5          # 文本垂直偏移比例（基于图表底部）
}

REFERENCE_PITCH = 442.0         # 标准音高 (Hz)，可设为440.0或442.0等常用值
HORIZONTAL_LINE = {
    'y_offset': 0,              # 横线基准高度（相对于文字）
    'max_width': 100,            # 最大宽度（单位：点）
    'max_cent': 25,             # 最大音分范围（绝对值）
    'linewidth': 20,           # 线宽
    'alpha': 1.0                # 透明度
}