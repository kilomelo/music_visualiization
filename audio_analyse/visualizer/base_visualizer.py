# visualizer/base_visualizer.py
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
from config import COLORS, BASE_PARAMS
from visualizer.spectrum_curve_layer import SpectrumCurveLayer
from visualizer.peak_layer import PeakLayer
from visualizer.melody_layer import MelodyLayer

class DataProtocol:
    def __init__(self):
        self.x_subband = None   # 频率子带轴
        self.x_new = None       # 插值后的频率轴
        self.spectrum = None    # 频谱数据 (interp_data, db_subband)
        self.volume = -np.inf   # 总体音量
        self.peaks = []         # 峰值数据
        self.current_time = 0.0 # 当前时间

    def update(self, **kwargs):
        """安全更新数据字段"""
        for key, value in kwargs.items():
            if not hasattr(self, key):
                raise AttributeError(f"'DataProtocol' 没有字段 '{key}'")
            setattr(self, key, value)

class BaseVisualizer:
    def __init__(self, audio_processor, layers):
        """
        :param audio_processor: 实现统一接口的音频处理器对象
        """
        self.audio_processor = audio_processor
        self.layers = layers
        self.fig, pos = self._init_base_plot()
        for layer in self.layers:
            layer.initialize(self.fig, pos)  # 使用独立坐标轴

    def _get_audio_chunk(self):
        """核心音频数据获取方法"""
        try:
            # 实时音频输入模式
            if isinstance(self.audio_processor, AudioProcessor):
                if not self.audio_processor.device_available:
                    return np.zeros()
                chunk = self.audio_processor.get_latest_block()
                
            # 文件播放模式
            elif isinstance(self.audio_processor, FileAudioProcessor):
                chunk = self.audio_processor.get_latest_block()
                
                # 自动循环逻辑
                if chunk is None and self.audio_processor.loop_playback:
                    self.audio_processor.restart()
                    chunk = self.audio_processor.get_latest_block()
            
            # 数据标准化
            if chunk is None:
                return np.zeros(BASE_PARAMS['n_fft'])
                
            # 统一转换为单声道
            if len(chunk.shape) > 1:
                chunk = chunk.mean(axis=1)
                
            return chunk
            
        except Exception as e:
            print(f"音频数据获取失败: {str(e)}")
            return np.zeros(BASE_PARAMS['n_fft'])  # 返回静音数据防止崩溃

    def _init_base_plot(self):
        """创建基础画布并返回共享位置信息"""
        fig = plt.figure(figsize=BASE_PARAMS['plot_size'])
        # 创建占位坐标轴用于获取默认布局位置
        ax = fig.add_subplot(111)
        base_position = ax.get_position()
        ax.remove()  # 移除占位坐标轴
        return fig, base_position
    
    def update(self, frame):
        """动画更新函数"""
        try:
            # 获取音频块
            chunk = self._get_audio_chunk()
            
            # 初始化数据容器
            data = DataProtocol()
            current_time = self.audio_processor.get_current_time()
            data.update(current_time=current_time)
            # 各图层处理数据
            artists = []
            for layer in self.layers:
                layer_artists = layer.process(chunk, data)
                artists.extend(layer_artists)
            return artists
        
        except Exception as e:
            print(f"更新失败: {str(e)}")
            return []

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