import sys
import os
import tempfile
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Qt5Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, QPushButton, QSlider, QWidget, QMessageBox, QLabel
from PyQt5.QtCore import Qt, QTimer, QUrl, QPoint
from PyQt5.QtGui import QCursor, QPainter, QColor, QPen
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from pydub import AudioSegment

class AudioPlayer(QMainWindow):
    def __init__(self, audio_path, csv_path):
        super().__init__()
        self.audio_path = audio_path
        self.csv_path = csv_path
        self.segment_duration = 5  # 每次加载5秒
        self.current_segment_start = 0  # 当前片段的起始时间
        self.current_segment_end = 0  # 当前片段的结束时间
        self.line_wave = None
        self.line_chart = None
        self.selection_rectangle = None
        self.original_data = None
        self.modified_data = None
        self.edit_modes = ['delete', 'octave_modify', 'fifth_modify']
        self.current_mode_index = 0  # 默认模式为删除模式
        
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

        # 时间段选择按钮组
        duration_layout = QHBoxLayout()
        durations = [5, 10, 20, 40]
        for duration in durations:
            button = QPushButton(f"{duration}秒")
            button.clicked.connect(lambda checked, d=duration: self.change_segment_duration(d))
            duration_layout.addWidget(button)
        layout.addLayout(duration_layout)

        # 初始化图表
        self.fig, (self.ax_wave, self.ax_chart) = plt.subplots(2, 1, figsize=(20, 10))
        self.canvas = FigureCanvas(self.fig)
        layout.addWidget(self.canvas)

        # 控制按钮和进度条
        control_layout = QHBoxLayout()
        self.prev_button = QPushButton("<< 向前")
        self.play_button = QPushButton("Play")
        self.pause_button = QPushButton("Pause")
        self.next_button = QPushButton("向后 >>")
        self.slider = QSlider(Qt.Horizontal)
        self.save_button = QPushButton("保存")
        self.undo_button = QPushButton("回退")
        self.mode_button = QPushButton("删除状态")  # 初始状态为删除状态
        
        control_layout.addWidget(self.prev_button)
        control_layout.addWidget(self.play_button)
        control_layout.addWidget(self.pause_button)
        control_layout.addWidget(self.next_button)
        control_layout.addWidget(self.slider)
        control_layout.addWidget(self.save_button)
        control_layout.addWidget(self.undo_button)
        control_layout.addWidget(self.mode_button)
        layout.addLayout(control_layout)

        main_widget.setLayout(layout)

        # 连接信号
        self.play_button.clicked.connect(self.play_audio)
        self.pause_button.clicked.connect(self.pause_audio)
        self.prev_button.clicked.connect(self.load_previous_segment)
        self.next_button.clicked.connect(self.load_next_segment)
        self.slider.sliderMoved.connect(self.set_audio_position)
        self.save_button.clicked.connect(self.save_modified_data)
        self.undo_button.clicked.connect(self.undo_changes)
        self.mode_button.clicked.connect(self.toggle_edit_mode)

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

        # 鼠标事件连接
        self.canvas.mpl_connect('button_press_event', self.on_mouse_press)
        self.canvas.mpl_connect('motion_notify_event', self.on_mouse_move)
        self.canvas.mpl_connect('button_release_event', self.on_mouse_release)

        # 初始状态设置
        self.save_button.setEnabled(False)
        self.undo_button.setEnabled(False)
        self.update_buttons_state()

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
            self.original_data = self.data.copy()  # 保存原始数据副本
            self.modified_data = self.data.copy()  # 保存修改后的数据副本
        except Exception as e:
            QMessageBox.critical(self, "错误", f"CSV加载错误: {e}")
            sys.exit(1)

    def load_segment(self):
        """加载当前片段"""
        # 清空现有图形元素
        for artist in self.ax_wave.lines + self.ax_chart.lines:
            artist.remove()
        
        # 移除现有选择矩形（如果存在）
        if self.selection_rectangle is not None:
            self.selection_rectangle.remove()
            self.selection_rectangle = None
        
        # 计算时间范围
        start_time = self.current_segment_start
        end_time = min(start_time + self.segment_duration, self.audio_length)
        self.current_segment_end = end_time  # 更新当前片段的结束时间
        
        # 更新波形图
        start_sample = int(start_time * self.sample_rate)
        end_sample = int(end_time * self.sample_rate)
        segment_samples = self.waveform[start_sample:end_sample]
        self.audio_time = np.linspace(0, end_time - start_time, len(segment_samples))

        self.ax_wave.clear()
        self.ax_wave.plot(self.audio_time, segment_samples, alpha=0.6, color='black')
        self.ax_wave.set_xlim(0, end_time - start_time)
        self.ax_wave.set_ylim(min(segment_samples), max(segment_samples))
        self.ax_wave.axis('off')  # 去掉轴
        
        # 更新分析图表
        segment_mask = (self.modified_data['Time (s)'] >= start_time) & (self.modified_data['Time (s)'] < end_time)
        pitch_log2 = np.log2(self.modified_data['Pitch (Hz)'][segment_mask])
        self.ax_chart.clear()
        scatter = self.ax_chart.scatter(
            self.modified_data['Time (s)'][segment_mask] - start_time,
            pitch_log2,
            c=self.modified_data['Loudness (dB)'][segment_mask],
            # cmap='Greens', s=5, edgecolors='none'
            cmap='viridis', s=5, edgecolors='none'
        )
        self.ax_chart.set_xlim(0, end_time - start_time)
        self.ax_chart.axis('off')  # 去掉轴
        
        # 初始化指示线
        self.line_wave = self.ax_wave.axvline(0, color='red', linewidth=1)
        self.line_chart = self.ax_chart.axvline(0, color='red', linewidth=1)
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
            self.update_buttons_state()

    def pause_audio(self):
        """暂停播放"""
        if self.media_player.state() == QMediaPlayer.PlayingState:
            self.media_player.pause()
            self.is_playing = False
            self.play_timer.stop()
            self.update_buttons_state()

    def update_progress_and_chart(self):
        """更新播放进度条和图表"""
        current_pos = self.media_player.position() / 1000  # 转换为秒
        relative_pos = current_pos - self.current_segment_start
        
        # 更新指示线位置
        if 0 <= relative_pos <= self.current_segment_end - self.current_segment_start:
            self.line_wave.set_xdata([relative_pos])
            self.line_chart.set_xdata([relative_pos])
            self.slider.setValue(int((relative_pos / (self.current_segment_end - self.current_segment_start)) * 100))
            self.canvas.draw_idle()

        # 检查播放进度是否超出当前片段
        if current_pos >= self.current_segment_end:
            self.pause_audio()
            self.media_player.setPosition(int(self.current_segment_end * 1000))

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
        if 0 <= relative_pos <= self.current_segment_end - self.current_segment_start:
            self.line_wave.set_xdata([relative_pos])
            self.line_chart.set_xdata([relative_pos])
            self.slider.setValue(int((relative_pos / (self.current_segment_end - self.current_segment_start)) * 100))
            self.canvas.draw_idle()

    def set_audio_position(self, value):
        """通过滑块设置播放位置"""
        if self.is_playing:
            self.media_player.pause()
        relative_pos = (value / 100) * (self.current_segment_end - self.current_segment_start)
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

    def on_mouse_press(self, event):
        """鼠标按下事件处理"""
        if event.button == 1:  # 左键
            if event.xdata is not None and event.ydata is not None:
                self.selection_start = event.xdata, event.ydata
                rect_color = self.get_rect_color()
                self.selection_rectangle = plt.Rectangle(
                    self.selection_start, 0, 0, fill=False, color=rect_color, linestyle='--'
                )
                self.ax_chart.add_patch(self.selection_rectangle)
                self.canvas.draw_idle()

    def on_mouse_move(self, event):
        """鼠标移动事件处理"""
        if self.selection_rectangle is not None and event.xdata is not None and event.ydata is not None:
            x0, y0 = self.selection_start
            x1, y1 = event.xdata, event.ydata
            width = x1 - x0
            height = y1 - y0
            self.selection_rectangle.set_width(width)
            self.selection_rectangle.set_height(height)
            self.canvas.draw_idle()

    def on_mouse_release(self, event):
        """鼠标释放事件处理"""
        if self.selection_rectangle is not None:
            x0, y0 = self.selection_start
            x1, y1 = event.xdata, event.ydata
            if x0 is not None and x1 is not None and y0 is not None and y1 is not None:
                x_min, x_max = min(x0, x1), max(x0, x1)
                y_min, y_max = min(y0, y1), max(y0, y1)
                
                current_mode = self.get_current_mode()  # 获取当前模式
                
                # 删除选定区域内的数据点（删除模式）
                if current_mode == 'delete':
                    mask = (
                        (self.modified_data['Time (s)'] >= self.current_segment_start + x_min) &
                        (self.modified_data['Time (s)'] <= self.current_segment_start + x_max) &
                        (np.log2(self.modified_data['Pitch (Hz)']) >= y_min) &
                        (np.log2(self.modified_data['Pitch (Hz)']) <= y_max)
                    )
                    self.modified_data.drop(self.modified_data[mask].index, inplace=True)
                    self.modified_data.reset_index(drop=True, inplace=True)
                    
                # 修改选定区域内的数据点（八度修改模式）
                elif current_mode == 'octave_modify':
                    mask = (
                        (self.modified_data['Time (s)'] >= self.current_segment_start + x_min) &
                        (self.modified_data['Time (s)'] <= self.current_segment_start + x_max) &
                        (np.log2(self.modified_data['Pitch (Hz)']) >= y_min) &
                        (np.log2(self.modified_data['Pitch (Hz)']) <= y_max)
                    )
                    self.modified_data.loc[mask, 'Pitch (Hz)'] /= 2
                    
                # 修改选定区域内的数据点（五度修改模式）
                elif current_mode == 'fifth_modify':
                    mask = (
                        (self.modified_data['Time (s)'] >= self.current_segment_start + x_min) &
                        (self.modified_data['Time (s)'] <= self.current_segment_start + x_max) &
                        (np.log2(self.modified_data['Pitch (Hz)']) >= y_min) &
                        (np.log2(self.modified_data['Pitch (Hz)']) <= y_max)
                    )
                    self.modified_data.loc[mask, 'Pitch (Hz)'] *= 2/3
                    
                # 更新图表
                self.load_segment()
                
                # 移除选择矩形
                self.selection_rectangle = None
                
                # 启用保存和回退按钮
                self.save_button.setEnabled(True)
                self.undo_button.setEnabled(True)

    def save_modified_data(self):
        """保存修改后的数据到CSV文件"""
        try:
            self.modified_data.to_csv(self.csv_path, index=False)
            QMessageBox.information(self, "成功", "数据已保存到CSV文件")
            self.original_data = self.modified_data.copy()  # 更新原始数据为最新修改的数据
            self.save_button.setEnabled(False)
            self.undo_button.setEnabled(False)  # 禁用回退按钮
        except Exception as e:
            QMessageBox.critical(self, "保存错误", f"保存数据失败: {e}")

    def undo_changes(self):
        """回退到原始数据"""
        self.modified_data = self.original_data.copy()
        self.load_segment()
        self.save_button.setEnabled(False)
        self.undo_button.setEnabled(False)

    def change_segment_duration(self, duration):
        """改变时间段长度"""
        if self.is_playing:
            QMessageBox.warning(self, "警告", "请先暂停播放后再调整时间段长度")
            return
        self.segment_duration = duration
        self.current_segment_start = 0  # 重置起始时间为0
        self.load_segment()

    def toggle_edit_mode(self):
        """切换编辑模式"""
        self.current_mode_index = (self.current_mode_index + 1) % len(self.edit_modes)
        self.update_mode_button_text()
        self.update_buttons_state()

    def get_current_mode(self):
        """获取当前编辑模式"""
        return self.edit_modes[self.current_mode_index]

    def get_rect_color(self):
        """根据当前模式返回矩形框的颜色"""
        mode = self.get_current_mode()
        if mode == 'delete':
            return 'blue'
        elif mode == 'octave_modify':
            return 'orange'
        elif mode == 'fifth_modify':
            return 'red'
        return 'blue'

    def update_mode_button_text(self):
        """更新模式按钮上的文本"""
        mode = self.get_current_mode()
        if mode == 'delete':
            self.mode_button.setText("删除状态")
        elif mode == 'octave_modify':
            self.mode_button.setText("八度修改状态")
        elif mode == 'fifth_modify':
            self.mode_button.setText("五度修改状态")

    def update_buttons_state(self):
        """更新按钮的状态"""
        self.prev_button.setEnabled(not self.is_playing and self.current_segment_start > 0)
        self.next_button.setEnabled(not self.is_playing and self.current_segment_start + self.segment_duration < self.audio_length)
        self.play_button.setEnabled(not self.is_playing)
        self.pause_button.setEnabled(self.is_playing)
        self.slider.setEnabled(not self.is_playing)
        self.save_button.setEnabled(not self.is_playing)
        self.undo_button.setEnabled(not self.is_playing)
        self.mode_button.setEnabled(not self.is_playing)
        for button in self.findChildren(QPushButton):
            if button.text() in ["5秒", "10秒", "20秒", "40秒"]:
                button.setEnabled(not self.is_playing)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    player = AudioPlayer("250218秋宵吟干音.wav", "qxy.csv")
    sys.exit(app.exec_())