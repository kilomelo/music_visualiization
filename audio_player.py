import sys
import os
import tempfile
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Qt5Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, QPushButton, QSlider, QWidget, QMessageBox
from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from pydub import AudioSegment

class AudioPlayer(QMainWindow):
    def __init__(self, audio_path, csv_path):
        super().__init__()
        self.audio_path = audio_path
        self.csv_path = csv_path
        self.segment_duration = 5  # 每次加载5秒
        self.current_segment_start = 0  # 当前片段的起始时间
        self.line_wave = None
        self.line_chart = None
        
        # 加载完整音频数据用于波形显示
        self.load_full_audio()
        
        # 初始化UI
        self.init_ui()
        
        # 加载CSV数据
        self.load_csv_data()
        
        # 加载当前片段
        self.load_segment()
        
        self.show()

    def init_ui(self):
        self.setWindowTitle("Audio Player with Visualization")
        self.setGeometry(100, 100, 2200, 800)

        # 主布局
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QVBoxLayout()

        # 初始化图表
        self.fig, (self.ax_wave, self.ax_chart) = plt.subplots(2, 1)
        self.canvas = FigureCanvas(self.fig)
        layout.addWidget(self.canvas)

        # 控制按钮和进度条
        control_layout = QHBoxLayout()
        self.prev_button = QPushButton("<< 向前")
        self.play_button = QPushButton("Play")
        self.pause_button = QPushButton("Pause")
        self.next_button = QPushButton("向后 >>")
        self.slider = QSlider(Qt.Horizontal)
        
        control_layout.addWidget(self.prev_button)
        control_layout.addWidget(self.play_button)
        control_layout.addWidget(self.pause_button)
        control_layout.addWidget(self.next_button)
        control_layout.addWidget(self.slider)
        layout.addLayout(control_layout)

        main_widget.setLayout(layout)

        # 连接信号
        self.play_button.clicked.connect(self.play_audio)
        self.pause_button.clicked.connect(self.pause_audio)
        self.prev_button.clicked.connect(self.load_previous_segment)
        self.next_button.clicked.connect(self.load_next_segment)
        self.slider.sliderMoved.connect(self.set_audio_position)

        # 初始化媒体播放器
        self.media_player = QMediaPlayer()
        # 设置媒体内容
        media_content = QMediaContent(QUrl.fromLocalFile(self.temp_media_path))
        if media_content.isNull():
            QMessageBox.critical(self, "错误", "无法加载音频文件")
            sys.exit(1)
        self.media_player.setMedia(media_content)
        self.media_player.positionChanged.connect(self.handle_position_changed)
        self.media_player.error.connect(self.handle_media_error)
        self.is_playing = False

        # 状态检查定时器
        self.play_timer = QTimer()
        self.play_timer.timeout.connect(self.update_progress_and_chart)

    def handle_media_error(self, error):
        QMessageBox.critical(self, "播放错误", f"媒体错误: {self.media_player.errorString()}")

    def load_full_audio(self):
        """加载完整音频数据用于波形显示"""
        try:
            self.audio = AudioSegment.from_file(self.audio_path)
            
            # 创建临时WAV文件
            temp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            self.audio.export(temp_wav.name, format="wav")
            self.temp_media_path = temp_wav.name  # 保存临时文件路径
            
            self.audio_length = self.audio.duration_seconds
            
            # 获取音频样本数据
            samples = np.array(self.audio.get_array_of_samples())
            if self.audio.channels == 2:
                samples = samples[::2]  # 转为单声道
            self.sample_rate = self.audio.frame_rate
            self.waveform = samples
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"音频加载失败: {str(e)}")
            sys.exit(1)

    # 在窗口关闭时清理临时文件
    def closeEvent(self, event):
        if hasattr(self, 'temp_media_path'):
            try:
                os.remove(self.temp_media_path)
            except Exception as e:
                print(f"Error deleting temp file: {e}")
        super().closeEvent(event)

    def load_csv_data(self):
        """加载CSV数据"""
        try:
            self.data = pd.read_csv(self.csv_path)
            self.time = self.data['Time (s)'].values
            self.pitch = self.data['Pitch (Hz)'].values
            self.loudness = self.data['Loudness (dB)'].values
        except Exception as e:
            QMessageBox.critical(self, "错误", f"CSV加载错误: {e}")
            sys.exit(1)

    def load_segment(self):
        """加载当前片段"""
        # 清空现有图形元素
        for artist in self.ax_wave.lines + self.ax_chart.lines:
            artist.remove()
        # 计算时间范围
        start_time = self.current_segment_start
        end_time = start_time + self.segment_duration
        
        # 更新波形图
        start_sample = int(start_time * self.sample_rate)
        end_sample = int(end_time * self.sample_rate)
        segment_samples = self.waveform[start_sample:end_sample]
        self.audio_time = np.linspace(0, self.segment_duration, len(segment_samples))

        self.ax_wave.clear()
        self.ax_wave.plot(self.audio_time, segment_samples, alpha=0.6)
        self.ax_wave.set_xlim(0, self.segment_duration)
        
        # 更新分析图表
        segment_mask = (self.time >= start_time) & (self.time < end_time)
        self.ax_chart.clear()
        self.ax_chart.scatter(
            self.time[segment_mask] - start_time,
            self.pitch[segment_mask],
            c=self.loudness[segment_mask],
            cmap='viridis', s=5, edgecolors='none'
        )
        self.ax_chart.set_xlim(0, self.segment_duration)

        # 初始化指示线
        self.line_wave = self.ax_wave.axvline(0, color='r', linewidth=1)
        self.line_chart = self.ax_chart.axvline(0, color='r', linewidth=1)
        # 强制延迟刷新
        QTimer.singleShot(100, self.canvas.draw)

        # 更新控件状态
        self.prev_button.setEnabled(start_time > 0)
        self.next_button.setEnabled(end_time < self.audio_length)
        self.slider.setRange(0, 100)

    def play_audio(self):
        """开始播放当前片段"""
        if self.media_player.state() != QMediaPlayer.PlayingState:
            start_pos = int(self.current_segment_start * 1000)  # 转换为毫秒
            current_pos = self.media_player.position()
            
            # 如果当前位置不在当前片段范围内则重置位置
            if not (start_pos <= current_pos < start_pos + self.segment_duration * 1000):
                self.media_player.setPosition(start_pos)
            
            self.media_player.play()
            self.is_playing = True
            self.play_timer.start(30)  # 更高的刷新频率

    def pause_audio(self):
        """暂停播放"""
        if self.media_player.state() == QMediaPlayer.PlayingState:
            self.media_player.pause()
            self.is_playing = False
            self.play_timer.stop()

    def update_progress_and_chart(self):
        """更新播放进度条和图表"""
        current_pos = self.media_player.position() / 1000  # 转换为秒
        relative_pos = current_pos - self.current_segment_start
        
        # 更新指示线位置
        if 0 <= relative_pos <= self.segment_duration:
            self.line_wave.set_xdata([relative_pos])
            self.line_chart.set_xdata([relative_pos])
            self.slider.setValue(int((relative_pos / self.segment_duration) * 100))
            self.canvas.draw_idle()

        # 检查播放进度是否超出当前片段
        segment_end = self.current_segment_start + self.segment_duration
        if current_pos >= segment_end:
            self.pause_audio()
            self.media_player.setPosition(int(segment_end * 1000))

    def handle_position_changed(self, position):
        """实时更新播放位置指示"""
        # 添加双重保护检查
        if (self.line_wave is None or 
            self.line_chart is None or 
            not hasattr(self.ax_wave, 'lines') or 
            not hasattr(self.ax_chart, 'lines')):
            return
        current_pos = position / 1000  # 转换为秒
        relative_pos = current_pos - self.current_segment_start
        
        # 更新指示线位置
        if 0 <= relative_pos <= self.segment_duration:
            self.line_wave.set_xdata([relative_pos])
            self.line_chart.set_xdata([relative_pos])
            self.slider.setValue(int((relative_pos / self.segment_duration) * 100))
            self.canvas.draw_idle()

    def set_audio_position(self, value):
        """通过滑块设置播放位置"""
        if self.is_playing:
            self.media_player.pause()
        relative_pos = (value / 100) * self.segment_duration
        new_pos = int((self.current_segment_start + relative_pos) * 1000)
        self.media_player.setPosition(new_pos)
        if self.is_playing:
            self.media_player.play()
        # 手动触发更新
        self.handle_position_changed(new_pos)

    def load_previous_segment(self):
        """加载前一个5秒片段"""
        new_start = max(0, self.current_segment_start - self.segment_duration)
        if new_start != self.current_segment_start:
            self.current_segment_start = new_start
            self.load_segment()
            if self.is_playing:
                self.play_audio()

    def load_next_segment(self):
        """加载下一个5秒片段"""
        new_start = self.current_segment_start + self.segment_duration
        if new_start < self.audio_length:
            self.current_segment_start = new_start
            self.load_segment()
            if self.is_playing:
                self.play_audio()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    player = AudioPlayer("sample.mp3", "output_data2.csv")
    sys.exit(app.exec_())