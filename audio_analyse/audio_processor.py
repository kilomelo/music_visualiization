# audio_processor.py - 处理音频输入输出
import sounddevice as sd
import librosa
import numpy as np
from collections import deque
import threading
import time
from config import BASE_PARAMS

class AudioProcessor:
    def __init__(self):
        self.stream = None
        self.audio_blocks = deque(maxlen=100)
        self.device_available = False
        self.data_ready = threading.Event()
        self._init_device_monitor()

    def _init_device_monitor(self):
        self.monitor_thread = threading.Thread(target=self._device_monitor, daemon=True)
        self.monitor_thread.start()

    def _device_monitor(self):
        while True:
            try:
                device_status = sd.query_devices()
                has_input = any(d['max_input_channels'] > 0 for d in device_status)
                
                if has_input != self.device_available:
                    self.device_available = has_input
                    self._handle_device_change()
                    
            except Exception as e:
                print(f"Device query error: {e}")
            time.sleep(DEVICE_CHECK_INTERVAL)

    def _handle_device_change(self):
        if self.device_available:
            self._start_stream()
        else:
            self._stop_stream()

    def _audio_callback(self, indata, frames, time, status):
        self.audio_blocks.append(indata[:, 0].copy())
        self.data_ready.set()

    def _start_stream(self):
        self._stop_stream()  # 确保关闭现有流
        try:
            self.stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                blocksize=CHUNK_SIZE,
                callback=self._audio_callback,
                dtype='float32'
            )
            self.stream.start()
        except Exception as e:
            print(f"Stream start failed: {e}")

    def _stop_stream(self):
        if self.stream and self.stream.active:
            self.stream.stop()
            self.stream.close()
        self.stream = None

    def get_latest_block(self):
        return self.audio_blocks[-1] if self.audio_blocks else np.zeros(CHUNK_SIZE)
    

class FileAudioProcessor:
    def __init__(self, file_path):
        self.file_path = file_path
        self.audio_blocks = []
        self.current_frame = 0
        self.data_ready = threading.Event()
        self.stream = None
        self._load_file()
        
    def _load_file(self):
        """加载音频文件并分割成块"""
        y, _ = librosa.load(self.file_path, sr=BASE_PARAMS['sample_rate'], mono=True)
        for i in range(0, len(y), BASE_PARAMS['chunk_size']):
            chunk = y[i:i+BASE_PARAMS['chunk_size']]
            if len(chunk) < BASE_PARAMS['chunk_size']:
                chunk = np.pad(chunk, (0, BASE_PARAMS['chunk_size'] - len(chunk)))
            self.audio_blocks.append(chunk)
            
    def start_stream(self):
        """启动文件音频流"""
        def callback(outdata, frames, time, status):
            if self.current_frame < len(self.audio_blocks):
                outdata[:] = self.audio_blocks[self.current_frame].reshape(-1, 1)
                self.current_frame += 1
                self.data_ready.set()
            else:
                raise sd.CallbackStop
                
        self.stream = sd.OutputStream(
            samplerate=BASE_PARAMS['sample_rate'],
            channels=1,
            blocksize=BASE_PARAMS['chunk_size'],
            callback=callback,
            dtype='float32'
        )
        self.stream.start()
        
    def get_latest_block(self):
        """获取最新音频块"""
        if self.current_frame == 0:
            return np.zeros(BASE_PARAMS['chunck_size'])
        return self.audio_blocks[self.current_frame - 1]
        
    def cleanup(self):
        """清理资源"""
        if self.stream and self.stream.active:
            self.stream.stop()
            self.stream.close()