import librosa
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib import patheffects
from scipy.interpolate import interp1d
import numpy as np
import sounddevice as sd
import threading
import subprocess
import sys
from collections import deque
import time
import platform
import matplotlib as mpl
from scipy.signal import find_peaks

last_time = time.time()
# 音频输入设备可用状态标志 (True表示检测到可用输入设备)
device_available = False  
# 设备状态检测间隔（单位：秒），控制检查音频设备插拔的频率
device_check_interval = 2  
# 频谱显示的最低频率（单位：Hz），低于此值的频率成分将被过滤
fmin = 100   
# 频谱显示的最高频率（单位：Hz），高于此值的频率成分将被过滤
fmax = 5000  
# 频谱图显示的最小幅度值（单位：dB），控制Y轴显示下限
amplitude_min = -60  
# 频谱图显示的最大幅度值（单位：dB），控制Y轴显示上限
amplitude_max = 60  
# 音频采样率（单位：Hz），标准CD音质采样率
sr = 44100  
# 音频块大小（单位：采样点数），影响实时处理的延迟和计算效率
chunk_size = 4096  
# FFT窗口长度（单位：采样点数），决定频率分辨率（越大分辨率越高）
n_fft = 4096  
# 分贝转换参考值，用于librosa.amplitude_to_db()计算相对dB值
ref_value = 1.0  

# 显示参数配置
USE_SMOOTHED_CURVE = True  # 是否使用插值平滑后的曲线进行显示（True=平滑，False=原始插值）
USE_SMOOTHED_FOR_PEAKS = True  # True=用插值平滑数据，False=用原始插值数据

# 峰值检测参数配置字典
PEAK_PARAMS = {
    'prominence': 5,      # 峰值最小突出度（单位：dB），用于排除微小波动
    'height': -50,        # 峰值最小高度（单位：dB），绝对幅度阈值
    'distance': 80,       # 峰值间最小间距（单位：插值后数组的索引数），防止邻近假峰
    'min_db': -40,        # 显示标注的最小分贝值，高于此值才会显示文字标注
    'min_freq': 100,      # 新增：检测的最低频率（Hz）
    'max_freq': 4000,     # 新增：检测的最高频率（Hz） 
    'text_offset': 0.05   # 文本水平偏移比例（基于对数坐标），控制文字与竖线间距
}

def shutdown_stream(stream):
    try:
        if stream and stream.active and isinstance(stream, sd.InputStream):
            stream.stop()
            stream.close()
    finally:
        stream = None

def main(audio_path):
    stream = None
    is_file_mode = bool(audio_path)
    audio_blocks = deque(maxlen=100) if not is_file_mode else []
    current_frame = 0
    data_ready = threading.Event()

    def device_monitor():
        if is_file_mode:
            return
        nonlocal stream, audio_blocks, hint_text
        global device_available

        while True:
            try:
                device_status = sd.query_devices()
            except Exception as e:
                print(f"Error querying devices: {e}")
                continue
            # 查询输入设备
            has_input = any(d['max_input_channels'] > 0 for d in device_status)
            
            # 状态变化处理
            if has_input != device_available:
                device_available = has_input
                
                if device_available:  # 设备连接
                    print("音频输入设备连接")
                    try:
                        shutdown_stream(stream)
                        def audio_callback(indata, frames, time, status):
                            audio_blocks.append(indata[:, 0].copy())
                            data_ready.set()
                        stream = sd.InputStream(
                            samplerate=sr,
                            channels=1,
                            blocksize=chunk_size,
                            callback=audio_callback,
                            dtype='float32'
                        )
                        stream.start()
                        hint_text.set_visible(False)
                        plt.draw()
                    except Exception as e:
                        print(f"设备初始化失败: {str(e)}")
                        hint_text.set_text("Audio input device init failed.")
                        hint_text.set_visible(True)
                        plt.pause(0.01)
                else:  # 设备断开
                    print("音频输入设备断开")
                    hint_text.set_visible(True)
                    plt.pause(0.01)
                    shutdown_stream(stream)
            time.sleep(device_check_interval)

    # 创建绘图对象
    fig, ax = plt.subplots(figsize=(12, 6))
    hint_text = ax.text(0.5, 0.5, "无音频输入设备，等待连接...", 
        fontsize=24, color='red', 
        ha='center', va='center',
        transform=ax.transAxes,
        visible=False)
    hint_text.set_path_effects([
        patheffects.Stroke(linewidth=2, foreground='white', alpha=0.7),
        patheffects.Normal()
    ])

    # 频率轴处理
    full_freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    valid_indices = (full_freqs >= fmin) & (full_freqs <= fmax)
    x_subband = full_freqs[valid_indices]
    x_new = np.logspace(np.log10(fmin), np.log10(fmax), 2000)
    
    # 初始化频谱线
    line, = ax.plot(x_new, np.full_like(x_new, -120), color='darkorange', lw=1.2, alpha=0.8)
    ax.set_xscale('log')
    ax.set_xlim(x_subband[0], x_subband[-1])
    ax.set_ylim(amplitude_min, amplitude_max)
    ax.set_ylabel('Amplitude (dB)')
    ax.set_xlabel('Frequency (Hz)')
    ax.grid(True, linestyle='--', alpha=0.6)

    peak_lines = []
    peak_texts = []

    if is_file_mode:  # 文件模式初始化
        y, _ = librosa.load(audio_path, sr=sr, mono=True)
        for i in range(0, len(y), chunk_size):
            chunk = y[i:i+chunk_size]
            if len(chunk) < chunk_size:
                chunk = np.pad(chunk, (0, chunk_size - len(chunk)))
            audio_blocks.append(chunk)

        def audio_callback(outdata, frames, time, status):
            nonlocal current_frame
            if current_frame < len(audio_blocks):
                outdata[:] = audio_blocks[current_frame].reshape(-1, 1)
                current_frame += 1
                data_ready.set()
            else:
                raise sd.CallbackStop
        stream = sd.OutputStream(
            samplerate=sr,
            channels=1,
            blocksize=chunk_size,
            callback=audio_callback,
            dtype='float32'
        )
        stream.start()
    else:  # 实时模式
        monitor_thread = threading.Thread(target=device_monitor, daemon=True)
        monitor_thread.start()

    def update(frame):
        nonlocal line, peak_lines, peak_texts
        if not is_file_mode and not device_available:
            return [line, hint_text]

        # 无新数据时快速返回
        if not data_ready.is_set():
            return [line, hint_text] + peak_lines + peak_texts

        # 清除旧标注
        for artist in peak_lines + peak_texts:
            artist.remove()
        peak_lines.clear()
        peak_texts.clear()

        try:
            # 获取音频数据块
            chunk = audio_blocks[-1] if audio_blocks else np.zeros(chunk_size)
            if is_file_mode:
                idx = current_frame - 1
                chunk = audio_blocks[idx] if idx < len(audio_blocks) else chunk
            
            # 填充零保证FFT长度
            if len(chunk) < n_fft:
                chunk = np.pad(chunk, (0, n_fft - len(chunk)))
            
            # STFT计算
            D = librosa.stft(chunk, n_fft=n_fft, center=False)
            magnitude = np.abs(D)
            db_spectrum = librosa.amplitude_to_db(magnitude, ref=ref_value).max(axis=1)
            db_subband = db_spectrum[valid_indices]  # 原始FFT数据
            
            # 双插值处理
            valid_mask = np.isfinite(db_subband)
            try:
                # 生成平滑曲线（用于峰值检测）
                f_smooth = interp1d(x_subband[valid_mask], db_subband[valid_mask], 
                    kind='cubic', bounds_error=False, fill_value=-120)
                db_smooth = f_smooth(x_new)
                
                # 生成原始插值曲线（用于显示）
                f_raw = interp1d(x_subband[valid_mask], db_subband[valid_mask],
                    kind='nearest', bounds_error=False, fill_value=-120)
                db_raw = f_raw(x_new)
            except:
                db_smooth = np.full_like(x_new, -120)
                db_raw = np.full_like(x_new, -120)
            
            # 根据显示模式选择数据源
            display_db = db_smooth if USE_SMOOTHED_CURVE else db_raw
            line.set_ydata(display_db)
            hint_text.set_visible(False)

            # 峰值检测（根据USE_SMOOTHED_FOR_PEAKS选择数据源）   <--- 修改点
            try:
                # 生成频率范围掩码
                freq_mask = (x_new >= PEAK_PARAMS['min_freq']) & (x_new <= PEAK_PARAMS['max_freq'])
                valid_x = x_new[freq_mask]
                
                # 根据配置选择数据源                          <--- 新增逻辑
                if USE_SMOOTHED_FOR_PEAKS:
                    valid_db = db_smooth[freq_mask]
                else:
                    valid_db = db_raw[freq_mask]
                
                # 在目标频段内检测峰值
                peaks, properties = find_peaks(
                    valid_db,
                    prominence=PEAK_PARAMS['prominence'],
                    height=PEAK_PARAMS['height'],
                    distance=PEAK_PARAMS['distance']
                )
                
                # 转换回全局索引
                global_peaks = np.where(freq_mask)[0][peaks]
                
                # 筛选显著峰值
                valid_mask = (properties["prominences"] > PEAK_PARAMS['prominence']) & \
                            (properties["peak_heights"] > PEAK_PARAMS['min_db'])
                valid_peaks = global_peaks[valid_mask]
                
                if len(valid_peaks) > 0:
                    precise_freqs = []
                    precise_dbs = []
                    
                    # 精确频率计算（抛物线插值）
                    for peak_idx in valid_peaks:
                        # 在原始FFT数据中找到最近点（始终基于原始数据） <--- 保持原始数据插值逻辑
                        approx_freq = x_new[peak_idx]
                        nearest_sub = np.argmin(np.abs(x_subband - approx_freq))
                        sub_idx = np.clip(nearest_sub, 1, len(x_subband)-2)
                        
                        # 三点抛物线插值
                        y0, y1, y2 = db_subband[sub_idx-1], db_subband[sub_idx], db_subband[sub_idx+1]
                        delta = 0.5 * (y0 - y2) / (y0 - 2*y1 + y2 + 1e-9)
                        delta = np.clip(delta, -0.5, 0.5)
                        
                        # 计算精确频率
                        freq_step = x_subband[1] - x_subband[0]
                        precise_freq = x_subband[sub_idx] + delta * freq_step
                        precise_freqs.append(precise_freq)
                        
                        # 根据显示模式选择DB值来源              <--- 与显示模式保持一致
                        precise_db = np.interp(precise_freq, x_new, display_db)
                        precise_dbs.append(precise_db)
                    
                    # 按幅度排序取前5
                    top5_indices = np.argsort(precise_dbs)[::-1][:5]
                    # 按频率排序
                    sorted_freqs = sorted(
                        [(precise_freqs[i], precise_dbs[i]) for i in top5_indices],
                        key=lambda x: x[0]
                    )
                    
                    # 绘制标注
                    for i, (freq, db) in enumerate(sorted_freqs):
                        # 检查频率是否在显示范围内
                        if not (PEAK_PARAMS['min_freq'] <= freq <= PEAK_PARAMS['max_freq']):
                            continue
                            
                        # 绘制竖线
                        pl = ax.vlines(
                            x=freq, ymin=ax.get_ylim()[0], ymax=db,
                            colors='darkred', linewidth=1, alpha=0.8, 
                            linestyle='--'
                        )
                        peak_lines.append(pl)
                        
                        # 文本标注
                        text_x = freq * (1 + PEAK_PARAMS['text_offset'])
                        text = ax.text(
                            text_x, amplitude_min + 5 * (i%2), f"{freq:.1f}",
                            color='darkred', fontsize=12, 
                            ha='left', va='bottom',
                            bbox=dict(facecolor='white', alpha=0.7, edgecolor='none', pad=1)
                        )
                        peak_texts.append(text)
            
            finally:
                data_ready.clear()

            return [line, hint_text] + peak_lines + peak_texts
        
        except Exception as e:
            return [line, hint_text]

    # 设置高频刷新（10ms）但实际更新由数据驱动
    ani = FuncAnimation(
        fig, update,
        interval=10,
        blit=True,
        cache_frame_data=False,
        init_func=lambda: [line, hint_text]
    )

    def on_close(event):
        nonlocal stream
        if not is_file_mode:
            shutdown_stream(stream)
    fig.canvas.mpl_connect('close_event', on_close)
    plt.show()
    if not is_file_mode:
        shutdown_stream(stream)

if __name__ == "__main__":
    print(sd.query_devices())
    audio_path = sys.argv[1] if len(sys.argv) > 1 else ""
    main(audio_path)