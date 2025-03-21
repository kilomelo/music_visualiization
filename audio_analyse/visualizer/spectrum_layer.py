# visualizer/spectrum_layer.py
import numpy as np
import librosa
from scipy.interpolate import interp1d
from config import *
from visualizer.base_layer import BaseLayer

class SpectrumLayer(BaseLayer):
    def __init__(self):
        self.x_subband, self.x_new = self._precompute_freq_axis()
        self.line = None
        self.current_volume = -np.inf
    @property
    def freq_axis(self):
        """提供频率轴数据接口"""
        return self.x_subband, self.x_new
    
    def _precompute_freq_axis(self):
        """预计算频率轴（同原逻辑）"""
        freqs = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=N_FFT)
        self.original_freq_mask = (freqs >= FREQ_RANGE[0]) & (freqs <= FREQ_RANGE[1])
        x_subband = freqs[self.original_freq_mask]
        x_new = np.logspace(np.log10(FREQ_RANGE[0]), np.log10(FREQ_RANGE[1]), 2000)
        return x_subband, x_new

    def initialize(self, fig, ax):
        """初始化频谱线"""
        self.ax = ax
        self.line, = self.ax.plot([], [], color=COLORS['spectrum'], lw=1.2, alpha=0.8)
        self.ax.set_xlim(self.x_subband[0], self.x_subband[-1])
        self.ax.set_ylim(*AMPLITUDE_RANGE)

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


    def process(self, chunk, data_protocol):
        # 计算频谱
        interp_data, db_subband = self._compute_spectrum(chunk)
        rms = np.sqrt(np.mean(chunk**2))  # 计算RMS
        volume = librosa.amplitude_to_db([rms], ref=REF_VALUE)[0]  # 转换为dB
        data_protocol.update(
            x_subband=self.x_subband if hasattr(self, 'x_subband') else None,
            x_new=self.x_new if hasattr(self, 'x_new') else None,
            spectrum=(interp_data, db_subband),
            volume=volume
        )
        
        # 更新频谱线
        self.line.set_data(self.x_new, interp_data['smooth'] if USE_SMOOTHED_CURVE else interp_data['raw'])
        return [self.line]