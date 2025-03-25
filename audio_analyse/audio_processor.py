# audio_processor.py - 处理音频输入输出
import sounddevice as sd
import librosa
import numpy as np
from collections import deque
import threading
import time
from config import BASE_PARAMS

class BaseAudioProcessor:
    def __init__(self):
        # 从配置获取参数
        self.sample_rate = BASE_PARAMS['default_sample_rate']
        self.chunk_size = BASE_PARAMS['chunk_size']
        self.stream = None
        self.audio_blocks = deque(maxlen=100)
        self.device_available = False
        self.data_ready = threading.Event()
        self.processed_blocks = 0  # 新增块计数器
        self.start_time = time.time()
        self._init_device_monitor()
        self.lock = threading.Lock()  # 线程安全锁
        self._observers = []

    def _init_device_monitor(self):
        """设备状态监控线程"""
        self.monitor_thread = threading.Thread(
            target=self._device_monitor, 
            daemon=True
        )
        self.monitor_thread.start()

    def _device_monitor(self):
        """持续监测输入设备状态"""
        while True:
            try:
                devices = sd.query_devices()
                has_input = False
                for d in devices:
                    if d['max_input_channels'] > 0:
                        has_input = True
                        self.sample_rate = d['default_samplerate']
                if has_input != self.device_available:
                    self.device_available = has_input
                    self._handle_device_change()
                    
            except Exception as e:
                print(f"设备查询错误: {e}")
            time.sleep(BASE_PARAMS['device_check_interval'])

    def _handle_device_change(self):
        """设备状态变化处理"""
        if self.device_available:
            self._notify_observers()
            self._start_stream()
        else:
            self._stop_stream()

    def _audio_callback(self, indata, frames, time_info, status):
        """音频输入回调"""
        with self.lock:
            self.audio_blocks.append(indata[:, 0].copy())
            self.processed_blocks += 1  # 块计数器递增
        self.data_ready.set()

    def _start_stream(self):
        """启动音频流"""
        self._stop_stream()  # 确保先停止现有流
        try:
            self.stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                blocksize=self.chunk_size,
                callback=self._audio_callback,
                dtype='float32'
            )
            self.stream.start()
        except Exception as e:
            print(f"流启动失败: {e}")

    def _stop_stream(self):
        """停止音频流"""
        if self.stream and self.stream.active:
            self.stream.stop()
            self.stream.close()
        self.stream = None

    def get_current_time(self):
        """获取当前音频处理时间（秒）"""
        return time.time() - self.start_time

    def get_latest_block(self):
        """获取最新音频块（线程安全）"""
        with self.lock:
            if self.audio_blocks:
                return self.audio_blocks[-1]
            return np.zeros(self.chunk_size)

    def add_params_observer(self, observer):
        """添加参数观察者"""
        if observer not in self._observers:
            self._observers.append(observer)
            # 立即通知当前参数
            self._notify_observers()

    def _notify_observers(self):
        """通知所有观察者"""
        params = (self.sample_rate, self.chunk_size)
        for observer in self._observers:
            # 确保线程安全（如果通知发生在其他线程）
            if callable(observer):
                observer(*params)
            elif hasattr(observer, 'on_audio_params_changed'):
                observer.on_audio_params_changed(*params)
        
class FileAudioProcessor:
    def __init__(self, file_path):
        self.file_path = file_path
        self.audio_blocks = []
        self.current_frame = 0
        self.data_ready = threading.Event()
        self.lock = threading.Lock()  # 线程安全锁
        self.stream = None
        self.loop_playback = True  # 新增循环播放标志
        # 从配置获取参数
        self.sample_rate = BASE_PARAMS['default_sample_rate']
        self.chunk_size = BASE_PARAMS['chunk_size']
        self._observers = []
        self._load_file()

    def _load_file(self):
        """加载并预处理音频文件"""
        try:
            y, original_sr = librosa.load(self.file_path, sr=None, mono=True)
            # 存储原始采样率
            self.original_sample_rate = original_sr
            if self.sample_rate != original_sr:
                self.sample_rate = original_sr  # 统一使用文件原始采样率
                self._notify_observers()
            total_frames = len(y)
            
            # 按块分割并填充
            for i in range(0, total_frames, self.chunk_size):
                chunk = y[i:i+self.chunk_size]
                if len(chunk) < self.chunk_size:
                    chunk = np.pad(chunk, (0, self.chunk_size - len(chunk)))
                self.audio_blocks.append(chunk)
                
            print(f"加载完成，总时长：{total_frames/self.sample_rate:.2f}秒")
        except Exception as e:
            print(f"文件加载失败: {str(e)}")
            raise

    def start_stream(self):
        """启动文件播放流"""
        def _audio_callback(outdata, frames, time_info, status):
            try:
                with self.lock:
                    if self.current_frame < len(self.audio_blocks):
                        outdata[:] = self.audio_blocks[self.current_frame].reshape(-1, 1)
                        self.current_frame += 1
                        self.data_ready.set()
                    else:
                        if self.loop_playback:  # 循环逻辑
                            self.current_frame = 0
                            print("\n循环播放")
                        else:
                            raise sd.CallbackStop
            except Exception as e:
                print(f"播放异常: {str(e)}")
                raise sd.CallbackStop

        self.stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=1,
            blocksize=self.chunk_size,
            callback=_audio_callback,
            dtype='float32'
        )
        self.stream.start()

    def get_latest_block(self):
        """返回带时间戳的有效数据"""
        with self.lock:
            if self.current_frame == 0:
                # 返回预静音数据
                return np.zeros(self.chunk_size) + 1e-6  # 避免零值问题
            return self.audio_blocks[self.current_frame - 1]

    def get_current_time(self):
        """增加时间偏移防止零值"""
        with self.lock:
            base_time = (self.current_frame * self.chunk_size) / self.sample_rate
            return max(base_time, 0.001)  # 确保最小正时间

    def add_params_observer(self, observer):
        """添加参数观察者"""
        if observer not in self._observers:
            self._observers.append(observer)
            # 立即通知当前参数
            self._notify_observers()

    def _notify_observers(self):
        """通知所有观察者"""
        params = (self.sample_rate, self.chunk_size)
        for observer in self._observers:
            # 确保线程安全（如果通知发生在其他线程）
            if callable(observer):
                observer(*params)
            elif hasattr(observer, 'on_audio_params_changed'):
                observer.on_audio_params_changed(*params)

    def cleanup(self):
        """清理资源"""
        if self.stream and self.stream.active:
            self.stream.stop()
            self.stream.close()
        print("文件处理器已清理")

    def restart(self):
        """重置播放进度"""
        self.current_frame = 0
        print("播放进度已重置")