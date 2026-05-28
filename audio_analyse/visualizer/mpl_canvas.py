# mpl_canvas.py
import threading
from collections import deque
import numpy as np
from matplotlib.figure import Figure
from matplotlib.animation import FuncAnimation
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from visualizer.spectrum_curve_layer import SpectrumCurveLayer
from visualizer.peak_layer import PeakLayer
from visualizer.melody_layer import MelodyLayer
from config import BASE_PARAMS, SPECTROGRAM_PARAMS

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
class MplCanvas(FigureCanvas):
    """自定义Matplotlib画布"""
    def __init__(self, parent=None):
        self.data_buffer = deque(maxlen=3)  # 缓冲最近3帧数据
        self.peak_history = []
        self.peak_history_lock = threading.Lock()
        self.compute_lock = threading.Lock()
        self.latest_artists = []
        self.waveform_drag_start = None
        self.analysis_range_changed_callback = None
        self.fig = Figure(facecolor='black')
        waveform_pos = [0, 0.88, 1, 0.12]
        spectrogram_pos = [0, 0.72, 1, 0.15]
        spectrum_pos = [0, 0, 1, 0.69]
        super().__init__(self.fig)
        self.render_interval = BASE_PARAMS['render_interval']
        self._init_waveform_axis(waveform_pos)
        self._init_spectrogram_axis(spectrogram_pos)
        self.layers = [SpectrumCurveLayer(), PeakLayer(), MelodyLayer()]
        for layer in self.layers:
            layer.initialize(self.fig, spectrum_pos)  # 使用独立坐标轴
        self._connect_waveform_events()

    def _init_waveform_axis(self, position):
        self.waveform_ax = self.fig.add_axes(position, frameon=False)
        self.waveform_ax.set_facecolor('black')
        self.waveform_ax.set_xlim(0, 1)
        self.waveform_ax.set_ylim(-1, 1)
        self.waveform_ax.axis('off')
        self.waveform_line, = self.waveform_ax.plot(
            [],
            [],
            color='#9AA6B2',
            lw=0.6,
            alpha=0.9,
        )
        self.spectrogram_image = None
        self.analysis_spans = []

    def _init_spectrogram_axis(self, position):
        self.spectrogram_ax = self.fig.add_axes(position, frameon=False)
        self.spectrogram_ax.set_facecolor('black')
        self.spectrogram_ax.set_xlim(0, 1)
        self.spectrogram_ax.set_ylim(*SPECTROGRAM_PARAMS['freq_range'])
        self.spectrogram_ax.tick_params(
            axis='y',
            colors='#9AA6B2',
            labelsize=8,
            length=2,
            pad=1,
        )
        self.spectrogram_ax.tick_params(axis='x', bottom=False, labelbottom=False)
        self.spectrogram_ax.set_yticks([
            SPECTROGRAM_PARAMS['freq_range'][0],
            sum(SPECTROGRAM_PARAMS['freq_range']) / 2,
            SPECTROGRAM_PARAMS['freq_range'][1],
        ])

    def _connect_waveform_events(self):
        self.mpl_connect('button_press_event', self._on_waveform_press)
        self.mpl_connect('motion_notify_event', self._on_waveform_motion)
        self.mpl_connect('button_release_event', self._on_waveform_release)

    def set_analysis_range_changed_callback(self, callback):
        self.analysis_range_changed_callback = callback

    def set_waveform(self, samples, sample_rate):
        samples = np.asarray(samples, dtype=float).flatten()
        if len(samples) == 0 or sample_rate <= 0:
            self.clear_waveform()
            return

        max_points = 6000
        if len(samples) > max_points:
            step = int(np.ceil(len(samples) / max_points))
            samples = samples[::step]
            time_axis = np.arange(len(samples)) * step / sample_rate
        else:
            time_axis = np.arange(len(samples)) / sample_rate

        peak = np.max(np.abs(samples))
        if peak > 0:
            samples = samples / peak

        self.waveform_line.set_data(time_axis, samples)
        self.waveform_ax.set_xlim(0, max(time_axis[-1], 0.001))
        self.waveform_ax.set_ylim(-1.05, 1.05)
        self.draw_idle()

    def set_spectrogram(self, samples, sample_rate):
        samples = np.asarray(samples, dtype=float).flatten()
        if len(samples) == 0 or sample_rate <= 0 or not SPECTROGRAM_PARAMS['visible']:
            self.clear_spectrogram()
            return

        n_fft = min(SPECTROGRAM_PARAMS['n_fft'], max(len(samples), 1))
        hop_length = min(SPECTROGRAM_PARAMS['hop_length'], n_fft)
        if len(samples) < n_fft:
            samples = np.pad(samples, (0, n_fft - len(samples)))

        window = np.hanning(n_fft)
        frame_count = 1 + max(0, (len(samples) - n_fft) // hop_length)
        spectra = []
        for frame in range(frame_count):
            start = frame * hop_length
            chunk = samples[start:start + n_fft]
            if len(chunk) < n_fft:
                chunk = np.pad(chunk, (0, n_fft - len(chunk)))
            spectrum = np.abs(np.fft.rfft(chunk * window))
            spectra.append(spectrum)

        if not spectra:
            self.clear_spectrogram()
            return

        spectrogram = np.array(spectra).T
        freqs = np.fft.rfftfreq(n_fft, d=1 / sample_rate)
        freq_min, freq_max = SPECTROGRAM_PARAMS['freq_range']
        freq_mask = (freqs >= freq_min) & (freqs <= freq_max)
        if not np.any(freq_mask):
            self.clear_spectrogram()
            return

        db = 20 * np.log10(spectrogram[freq_mask] + 1e-12)
        db = db - np.max(db)
        dynamic_range = SPECTROGRAM_PARAMS['dynamic_range_db']
        db = np.clip(db, -dynamic_range, 0)

        if self.spectrogram_image:
            self.spectrogram_image.remove()
        duration = len(samples) / sample_rate
        self.spectrogram_image = self.spectrogram_ax.imshow(
            db,
            origin='lower',
            aspect='auto',
            interpolation='nearest',
            cmap=SPECTROGRAM_PARAMS['cmap'],
            vmin=-dynamic_range,
            vmax=0,
            extent=[0, max(duration, 0.001), freq_min, freq_max],
            zorder=0,
        )
        self.spectrogram_ax.set_xlim(0, max(duration, 0.001))
        self.spectrogram_ax.set_ylim(freq_min, freq_max)
        self.draw_idle()

    def clear_spectrogram(self):
        if self.spectrogram_image:
            self.spectrogram_image.remove()
            self.spectrogram_image = None
        self.spectrogram_ax.set_xlim(0, 1)
        self.spectrogram_ax.set_ylim(*SPECTROGRAM_PARAMS['freq_range'])
        self.draw_idle()

    def clear_waveform(self):
        self.waveform_line.set_data([], [])
        self.clear_spectrogram()
        self.set_analysis_range(None, None)
        self.draw_idle()

    def set_analysis_range(self, start_time, end_time):
        self._clear_analysis_spans()
        if start_time is not None and end_time is not None and end_time > start_time:
            for ax in (self.waveform_ax, self.spectrogram_ax):
                self.analysis_spans.append(
                    ax.axvspan(
                        start_time,
                        end_time,
                        color='#4080FF',
                        alpha=0.28,
                        zorder=1,
                    )
                )
        self.draw_idle()

    def _clear_analysis_spans(self):
        for span in self.analysis_spans:
            span.remove()
        self.analysis_spans = []

    def _is_file_overview_axis(self, axis):
        return axis in (self.waveform_ax, self.spectrogram_ax)

    def _on_waveform_press(self, event):
        if event.button != 1 or not self._is_file_overview_axis(event.inaxes) or event.xdata is None:
            return
        if len(self.waveform_line.get_xdata()) == 0:
            return
        self.waveform_drag_start = self._clamp_waveform_time(event.xdata)
        self.set_analysis_range(self.waveform_drag_start, self.waveform_drag_start)

    def _on_waveform_motion(self, event):
        if self.waveform_drag_start is None or not self._is_file_overview_axis(event.inaxes) or event.xdata is None:
            return
        current_time = self._clamp_waveform_time(event.xdata)
        start_time, end_time = sorted((self.waveform_drag_start, current_time))
        self.set_analysis_range(start_time, end_time)

    def _on_waveform_release(self, event):
        if self.waveform_drag_start is None:
            return
        if event.xdata is None:
            self.waveform_drag_start = None
            return

        current_time = self._clamp_waveform_time(event.xdata)
        start_time, end_time = sorted((self.waveform_drag_start, current_time))
        self.waveform_drag_start = None
        if end_time - start_time <= 0.001:
            return

        self.set_analysis_range(start_time, end_time)
        if self.analysis_range_changed_callback:
            self.analysis_range_changed_callback(start_time, end_time)

    def _clamp_waveform_time(self, value):
        x_min, x_max = self.waveform_ax.get_xlim()
        return min(max(float(value), x_min), x_max)

    def compute(self, current_time, chunk):
        with self.compute_lock:
            data = self._process_layers(current_time, chunk, self.layers)
        self.data_buffer.append(data)
        self._append_peak_history(data)

    def compute_peak_record(self, current_time, chunk):
        """Compute spectrum/peak data without updating the rendered animation."""
        with self.compute_lock:
            data = self._process_layers(current_time, chunk, self.layers[:2])
        return {
            'time': data.current_time,
            'peaks': list(data.peaks),
            'volume': data.volume,
        }

    def _process_layers(self, current_time, chunk, layers):
        data = DataProtocol()
        data.update(current_time=current_time)
        for layer in layers:
            layer.process(chunk, data)
        return data

    def _append_peak_history(self, data):
        record = {
            'time': data.current_time,
            'peaks': list(data.peaks),
            'volume': data.volume,
        }
        with self.peak_history_lock:
            self.peak_history.append(record)

    def get_peak_history(self, start_time, end_time):
        with self.peak_history_lock:
            return [
                record.copy()
                for record in self.peak_history
                if start_time <= record['time'] <= end_time
            ]

    def update_plot(self, frame):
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
                
            return self.latest_artists + self._get_waveform_artists()
        except Exception as e:
            print(f"渲染失败: {str(e)}")
            return []

    def _get_waveform_artists(self):
        artists = [self.waveform_line]
        if self.spectrogram_image:
            artists.append(self.spectrogram_image)
        artists.extend(self.analysis_spans)
        return artists

    def start_animation(self):
        """启动动画"""
        if not self.data_buffer:
            self.compute(0.0, np.zeros(BASE_PARAMS['n_fft']))
        self.ani = FuncAnimation(
            self.fig, 
            self.update_plot,
            interval=self.render_interval*1000,
            blit=True,
            cache_frame_data=False
        )

    def clean(self):
        self.data_buffer.clear()
        with self.peak_history_lock:
            self.peak_history.clear()
        for layer in self.layers:
            layer.clean()

    def on_audio_params_changed(self, sample_rate, chunk_size, n_fft):
        """响应音频参数变化"""
        for layer in self.layers:
            layer.on_audio_params_changed(sample_rate, chunk_size, n_fft)
