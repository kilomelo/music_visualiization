# visualizer/base_visualizer.py
import numpy as np
import time
import threading
from collections import deque
import librosa
from scipy.interpolate import interp1d
from scipy.signal import find_peaks
import matplotlib.pyplot as plt
from matplotlib import patheffects
from matplotlib.animation import FuncAnimation
from audio_processor import RealtimeAudioProcessor, FileAudioProcessor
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
        self.artists = []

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

        self._init_render_pipeline()

    def _init_render_pipeline(self):
        """初始化渲染管线"""
        # 共享数据缓冲区
        self.data_buffer = deque(maxlen=3)  # 缓冲最近3帧数据
        self.latest_artists = []
        
        # 控制参数
        self.processing = True
        self.render_interval = BASE_PARAMS['render_interval']
        self.compute_interval = BASE_PARAMS['compute_interval']
        
        # 创建独立线程
        self.compute_thread = threading.Thread(target=self._compute_loop)
        self.compute_thread.start()

    def _compute_loop(self):
        """高频计算循环（生产者）"""
        while self.processing:
            start_time = time.time()
            if self.audio_processor.data_ready.is_set():
                # 获取并处理数据
                chunk = self._get_audio_chunk()
                if chunk is not None:
                    data = DataProtocol()
                    data.update(current_time=self.audio_processor.get_current_time())
                    for layer in self.layers:
                        layer.process(chunk, data)
                    self.data_buffer.append(data)
                self.audio_processor.data_ready.clear()
                
            # 精确控制计算频率
            elapsed = time.time() - start_time
            sleep_time = max(0, self.compute_interval - elapsed)
            time.sleep(sleep_time)

    def _get_audio_chunk(self):
        """核心音频数据获取方法"""
        try:
            # 实时音频输入模式
            if isinstance(self.audio_processor, RealtimeAudioProcessor):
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
                return np.zeros(self.audio_processor.n_fft)
                
            # 统一转换为单声道
            if len(chunk.shape) > 1:
                chunk = chunk.mean(axis=1)
                
            return chunk
            
        except Exception as e:
            print(f"音频数据获取失败: {str(e)}")
            return np.zeros(self.audio_processor.n_fft)  # 返回静音数据防止崩溃

    def _init_base_plot(self):
        """创建基础画布并返回共享位置信息"""
        plt.style.use('dark_background')
        fig = plt.figure(
            figsize=BASE_PARAMS['plot_size'],
            facecolor='black',
        )
        # 设置全屏参数
        fig.subplots_adjust(
            left=0,    # 左边界
            right=1,   # 右边界
            bottom=0,  # 下边界
            top=1,     # 上边界
            wspace=0,  # 水平间距
            hspace=0   # 垂直间距
        )
        return fig, [0, 0, 1, 1]  # 返回全尺寸坐标轴位置
    
    def update(self, frame):
        """低频渲染更新（消费者）"""
        try:
            # 获取最新数据
            if self.data_buffer:
                data = self.data_buffer.pop()
                artists = []
                for layer in self.layers:
                    a = layer.draw(data)
                    if a is None:
                        print(f'{layer}渲染失败')
                    # elif a == []:
                        # print(f'{layer}渲染为空')
                    else: artists.extend(a)
                self.latest_artists = artists
                
            return self.latest_artists
        except Exception as e:
            print(f"渲染失败: {str(e)}")
            return []

    def start_animation(self):
        """启动动画"""
        ani = FuncAnimation(
            self.fig, 
            self.update,
            interval=self.render_interval*1000,
            blit=True,
            cache_frame_data=False
        )
        self.fig.canvas.mpl_connect('close_event', self.cleanup)
        plt.show()

    def cleanup(self, event):
        """清理资源"""
        self.processing = False
        self.compute_thread.join()