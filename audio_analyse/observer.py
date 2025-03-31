# observer.py
from abc import ABC, abstractmethod

class AudioParamsObserver(ABC):
    @abstractmethod
    def on_audio_params_changed(self, sample_rate, chunk_size, n_fft):
        """当音频参数变化时被调用"""
        pass