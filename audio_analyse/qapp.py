import sys
import os
import time
import threading
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QListWidget, QListWidgetItem
)
from PyQt5.QtCore import Qt
from audio_processor import RealtimeAudioProcessor, FileAudioProcessor
from visualizer.mpl_canvas import MplCanvas
from config import BASE_PARAMS

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        if len(sys.argv) > 1:  # 文件模式
            self.audio_processor = FileAudioProcessor(sys.argv[1])
            self.audio_processor.start_stream()
        else:                  # 实时模式
            self.audio_processor = RealtimeAudioProcessor()
        self._init_ui()
        self._connect_signals()
        # 控制参数
        self.processing = True
        self.compute_interval = BASE_PARAMS['compute_interval']
        
        # 创建独立线程
        self.compute_thread = threading.Thread(target=self._compute_loop)
        self.compute_thread.start()

        self.canvas.start_animation()

    def _init_ui(self):
        """初始化界面布局"""
        self.setWindowTitle("Audio Visualizer")
        self.setGeometry(100, 100, *BASE_PARAMS['window_size'])

        # 主布局分为左右两部分
        main_widget = QWidget()
        main_layout = QHBoxLayout()
        main_widget.setLayout(main_layout)

        # 左侧图表区
        self.canvas = MplCanvas(self)
        main_layout.addWidget(self.canvas, stretch=5)
        self.audio_processor.add_params_observer(self.canvas)
        
        # 右侧控件区
        control_widget = QWidget()
        control_layout = QVBoxLayout()
        control_widget.setLayout(control_layout)

        # 上部按钮区
        btn_group = QWidget()
        btn_layout = QVBoxLayout()
        btn_group.setLayout(btn_layout)
        
        self.btn_play = QPushButton("▶ Play")
        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_stop = QPushButton("⏹ Stop")
        btn_layout.addWidget(self.btn_play)
        btn_layout.addWidget(self.btn_pause)
        btn_layout.addWidget(self.btn_stop)
        
        # 下部文件列表区
        self.file_list = QListWidget()
        self._load_audio_files()
        
        # 设置列表样式
        self.file_list.setStyleSheet("""
            QListWidget::item:hover { background: #505050; }
            QListWidget::item:selected { background: #406080; }
        """)
        self.file_list.setAlternatingRowColors(True)

        control_layout.addWidget(btn_group, stretch=1)
        control_layout.addWidget(self.file_list, stretch=3)
        main_layout.addWidget(control_widget, stretch=1)
        
        self.setCentralWidget(main_widget)

    def _connect_signals(self):
        """连接信号与槽"""
        # 按钮点击事件
        self.btn_play.clicked.connect(lambda: print("Play button clicked"))
        self.btn_pause.clicked.connect(lambda: print("Pause button clicked"))
        self.btn_stop.clicked.connect(lambda: print("Stop button clicked"))
        
        # 文件列表双击事件
        self.file_list.itemDoubleClicked.connect(self._on_file_selected)

    def _load_audio_files(self):
        """加载音频文件列表"""
        audio_files = [
            f for f in os.listdir('.')
            if f.lower().endswith(('.wav', '.mp3', '.ogg'))
        ]
        for file in sorted(audio_files):
            item = QListWidgetItem(file)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.file_list.addItem(item)

    def _on_file_selected(self, item):
        """处理文件选择事件"""
        print(f"Selected file: {item.text()}")
        # 在此处添加文件加载逻辑

    def _compute_loop(self):
        """高频计算循环"""
        while self.processing:
            start_time = time.time()
            if self.audio_processor.data_ready.is_set():
                # 获取并处理数据
                chunk = self._get_audio_chunk()
                if chunk is not None:
                    self.canvas.compute(self.audio_processor.get_current_time(), self._get_audio_chunk())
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

    def closeEvent(self, event):        
        print("Closing application...")
        self.processing = False
        self.compute_thread.join()
        self.audio_processor.cleanup()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())