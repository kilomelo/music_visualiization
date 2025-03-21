# visualizer.py
import numpy as np
import librosa
from scipy.interpolate import interp1d
from scipy.signal import find_peaks
import matplotlib.pyplot as plt
from matplotlib import patheffects
from matplotlib.animation import FuncAnimation
from audio_processor import AudioProcessor, FileAudioProcessor
from peak_detector import PeakDetector
from pitch_utils import PitchConverter

from config import (
    FREQ_RANGE, AMPLITUDE_RANGE, COLORS,
    SAMPLE_RATE, N_FFT, USE_SMOOTHED_CURVE,
    USE_SMOOTHED_FOR_PEAKS, PEAK_PARAMS, REF_VALUE,
    REFERENCE_PITCH, HORIZONTAL_LINE
)

class SpectrumVisualizer:
    def __init__(self, audio_processor):
        # 新增音高转换器
        self.pitch_converter = PitchConverter(reference=REFERENCE_PITCH)
        # 预计算频率轴
        self.x_subband, self.x_new = self._precompute_freq_axis()

        self.audio_processor = audio_processor
        self.fig, self.ax = self._init_plot()
        self.line = self._init_spectrum_line()
        self.hint_text = self._init_hint_text()
        self.peak_artifacts = {'lines': [], 'texts': []}
        # 初始化峰值检测器
        self.peak_detector = PeakDetector(
            x_subband=self.x_subband,
            x_new=self.x_new
        )
        
    def _init_plot(self):
        fig, ax = plt.subplots(figsize=(12, 6))
        ax.set_xscale('log')
        ax.set_xlim(self.x_subband[0], self.x_subband[-1])
        ax.set_ylim(*AMPLITUDE_RANGE)
        ax.grid(True, linestyle='--', alpha=0.6)
        ax.set_ylabel('Amplitude (dB)')
        ax.set_xlabel('Frequency (Hz)')
        return fig, ax

    def _init_spectrum_line(self):
        line, = self.ax.plot([], [], color=COLORS['spectrum'], lw=1.2, alpha=0.8)
        return line

    def _init_hint_text(self):
        text = self.ax.text(0.5, 0.5, "No audio input device.", 
            fontsize=24, color=COLORS['hint_text'],
            ha='center', va='center', 
            transform=self.ax.transAxes,
            visible=False)
        text.set_path_effects([
            patheffects.Stroke(linewidth=2, foreground='white', alpha=0.7),
            patheffects.Normal()
        ])
        return text

    def _precompute_freq_axis(self):
        """预计算频率轴信息"""
        freqs = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=N_FFT)
        # 保存原始频率的掩码
        self.original_freq_mask = (freqs >= FREQ_RANGE[0]) & (freqs <= FREQ_RANGE[1]) 
        x_subband = freqs[self.original_freq_mask]
        x_new = np.logspace(np.log10(FREQ_RANGE[0]), 
                        np.log10(FREQ_RANGE[1]), 
                        2000)
        return x_subband, x_new

    def _compute_spectrum(self, chunk):
        """核心频谱计算逻辑"""
        # 数据填充
        if len(chunk) < N_FFT:
            chunk = np.pad(chunk, (0, N_FFT - len(chunk)))
        # --- 新增：计算音频块整体音量 ---
        rms = np.sqrt(np.mean(chunk**2))  # 计算RMS
        self.current_volume = librosa.amplitude_to_db([rms], ref=REF_VALUE)[0]  # 转换为dB
        # STFT计算
        D = librosa.stft(chunk, n_fft=N_FFT, center=False)
        magnitude = np.abs(D)
        db_spectrum = librosa.amplitude_to_db(magnitude, ref=REF_VALUE).max(axis=1)
        
        # 使用预存的原始频率掩码
        self.db_subband = db_spectrum[self.original_freq_mask]  # 关键修复点
        
        # 双插值处理
        interp_data = {}
        try:
            # 平滑插值
            f_smooth = interp1d(self.x_subband, self.db_subband, 
                            kind='cubic', bounds_error=False, 
                            fill_value=-120)
            interp_data['smooth'] = f_smooth(self.x_new)
            
            # 原始插值
            f_raw = interp1d(self.x_subband, self.db_subband, 
                        kind='nearest', bounds_error=False,
                        fill_value=-120)
            interp_data['raw'] = f_raw(self.x_new)
        except Exception as e:
            print(f"插值异常: {str(e)}")
            interp_data['smooth'] = np.full_like(self.x_new, -120)
            interp_data['raw'] = np.full_like(self.x_new, -120)
            
        return interp_data, self.db_subband  # 返回插值数据和原始子带数据

    def _update_peaks(self, interp_data, db_subband):
        """峰值检测与标注更新"""
        # 清空旧标注
        self._clear_peaks()
        if self.current_volume < PEAK_PARAMS['volume_threshold']:
            # print(f"音量过低({self.current_volume:.1f}dB)，跳过峰值检测")
            return
        try:
            # 检测峰值
            sorted_peaks = self.peak_detector.detect_peaks(interp_data, db_subband)
            # 绘制新标注
            self._draw_peaks(sorted_peaks)
        except Exception as e:
            print(f"峰值更新失败: {str(e)}")

    def _clear_peaks(self):
        """清除所有峰值标注"""
        for artist in self.peak_artifacts['lines'] + self.peak_artifacts['texts']:
            artist.remove()
        self.peak_artifacts = {'lines': [], 'texts': []}

    def _draw_peaks(self, sorted_peaks):
        """绘制峰值标注（新增音分横线）"""
        for i, (freq, db) in enumerate(sorted_peaks):
            # 获取音高信息
            note_name, cents = self.pitch_converter.get_nearest_pitch_info(freq)
            
            # 生成标注文本
            text_line1 = f"{freq:.1f} Hz"
            text_line2 = f"{note_name} {int(cents):+d}" if note_name else ""

            # --- 绘制竖线（保持原有逻辑）---
            vline = self.ax.vlines(
                x=freq, 
                ymin=AMPLITUDE_RANGE[0], 
                ymax=db,
                colors=COLORS['peaks'],
                linewidth=1,
                alpha=0.8,
                linestyle='--'
            )
            self.peak_artifacts['lines'].append(vline)
            
            # --- 文本标注（保持原有逻辑）---
            text_x = freq * (1 + PEAK_PARAMS['text_x_offset'])
            text_y = AMPLITUDE_RANGE[0] + PEAK_PARAMS['text_y_offset'] + PEAK_PARAMS['text_fontsize'] * (i % 2)
            text = self.ax.text(
                text_x, 
                text_y,
                f"{text_line1}\n{text_line2}",
                color=COLORS['peaks'],
                fontsize=PEAK_PARAMS['text_fontsize'],
                ha='left',
                va='bottom',
                bbox=dict(
                    facecolor='white',
                    alpha=0.7,
                    edgecolor='none',
                    pad=1
                )
            )
            self.peak_artifacts['texts'].append(text)

            # --- 新增：音分横线 ---
            if note_name and abs(cents) > 0.5:  # 忽略微小偏差
                # 计算相对宽度
                cents_abs = min(abs(cents), HORIZONTAL_LINE['max_cent'])
                width_ratio = cents_abs / HORIZONTAL_LINE['max_cent']
                line_width = HORIZONTAL_LINE['max_width'] * width_ratio
                
                # 计算横线位置
                y_pos = AMPLITUDE_RANGE[0] + HORIZONTAL_LINE['y_offset']
                
                if cents > 0:  # 频率偏高，右对齐
                    x_start = freq
                    x_end = freq * (1 + line_width * 0.001)  # 对数坐标适配
                else:          # 频率偏低，左对齐
                    x_end = freq
                    x_start = freq / (1 + line_width * 0.001)
                    
                # 绘制横线
                hline = self.ax.hlines(
                    y=y_pos,
                    xmin=x_start,
                    xmax=x_end,
                    colors=COLORS['pitch_deviation_line_above'] if cents > 0 else COLORS['pitch_deviation_line_below'],
                    linewidth=HORIZONTAL_LINE['linewidth'],
                    alpha=HORIZONTAL_LINE['alpha']
                )
                self.peak_artifacts['lines'].append(hline)
            
    def update(self, frame):
        """动画更新函数"""
        # 获取音频数据
        try:
            if hasattr(self.audio_processor, 'get_latest_block'):
                chunk = self.audio_processor.get_latest_block()
            else:  # 兼容原始代码结构
                chunk = np.zeros(N_FFT)
        except Exception as e:
            print(f"获取音频数据失败: {str(e)}")
            return [self.line, self.hint_text]
        
        # 计算频谱
        interp_data, db_subband = self._compute_spectrum(chunk)
        display_db = interp_data['smooth'] if USE_SMOOTHED_CURVE else interp_data['raw']
        
        # 更新频谱线
        self.line.set_data(self.x_new, display_db)
        
        # 更新峰值标注
        self._update_peaks(interp_data, db_subband)
        
        # 更新设备提示
        if isinstance(self.audio_processor, AudioProcessor):
            self.hint_text.set_visible(not self.audio_processor.device_available)
        else:  # 文件模式隐藏提示
            self.hint_text.set_visible(False)
            
        return [self.line, self.hint_text] + \
            self.peak_artifacts['lines'] + \
            self.peak_artifacts['texts']

    def start_animation(self):
        """启动动画"""
        ani = FuncAnimation(
            self.fig, 
            self.update,
            interval=10,
            blit=True,
            cache_frame_data=False
        )
        plt.show()