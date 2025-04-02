# control_panel.py
import os
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, 
    QListWidget, QListWidgetItem, QSlider, QLabel
)
from PyQt5.QtCore import Qt, pyqtSignal

class ControlPanel(QWidget):
    # 自定义信号
    file_selected = pyqtSignal(str)
    play_clicked = pyqtSignal()
    pause_clicked = pyqtSignal()
    record_mode_clicked = pyqtSignal()
    slider_released = pyqtSignal(int)
    slider_moved = pyqtSignal(int)
    slider_pressed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()
        self.slider_being_controlled = False  # 新增状态标志
        self._connect_internal_signals()

    def _init_ui(self):
        """初始化界面布局"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        
        # 进度条组件
        self.progress_slider = QSlider(Qt.Horizontal)
        self.time_label = QLabel("00:00 / 00:00")
        self._init_progress_style()
        
        # 按钮组
        self.btn_play = QPushButton("▶ Play")
        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_record_mode = QPushButton("Record mode")
        
        # 文件列表
        self.file_list = QListWidget()
        self._init_list_style()
        
        # 布局结构
        layout.addWidget(self.progress_slider)
        layout.addWidget(self.time_label)
        layout.addWidget(self._create_btn_group())
        layout.addWidget(self.file_list)

    def _init_progress_style(self):
        """进度条样式初始化"""
        self.progress_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                background: #404040;
                height: 6px;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #4080FF;
                border-radius: 3px;
            }
            QSlider::add-page:horizontal {
                background: #404040;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #FFFFFF;
                width: 12px;
                margin: -4px 0;
                border-radius: 6px;
            }
        """)

    def _init_list_style(self):
        """文件列表样式初始化"""
        self.file_list.setStyleSheet("""
            QListWidget::item:hover { background: #505050; }
            QListWidget::item:selected { background: #406080; }
        """)
        self.file_list.setAlternatingRowColors(True)

    def _create_btn_group(self):
        """创建按钮容器"""
        btn_group = QWidget()
        layout = QVBoxLayout(btn_group)
        layout.addWidget(self.btn_play)
        layout.addWidget(self.btn_pause)
        layout.addWidget(self.btn_record_mode)
        return btn_group

    def _connect_internal_signals(self):
        """内部信号连接"""
        self.file_list.itemDoubleClicked.connect(
            lambda item: self.file_selected.emit(item.text())
        )
        self.btn_play.clicked.connect(self.play_clicked)
        self.btn_pause.clicked.connect(self.pause_clicked)
        self.btn_record_mode.clicked.connect(self.record_mode_clicked)
        self.progress_slider.sliderReleased.connect(
            lambda: self.slider_released.emit(self.progress_slider.value())
        )
        self.progress_slider.sliderPressed.connect(self._on_slider_pressed)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)

    def update_button_state(self, is_file_mode):
        """更新按钮状态"""
        self.btn_play.setEnabled(is_file_mode)
        self.btn_pause.setEnabled(is_file_mode)
        self.btn_record_mode.setEnabled(is_file_mode)

    def _on_slider_pressed(self):
        self.slider_being_controlled = True
        self.slider_pressed.emit()

    def _on_slider_released(self):
        self.slider_being_controlled = False
    # 公共接口
    def update_file_list(self):
        """更新文件列表"""
        self.file_list.clear()
        audio_files = [
            f for f in os.listdir('.')
            if f.lower().endswith(('.wav', '.mp3', '.ogg'))
        ]
        for file in sorted(audio_files):
            item = QListWidgetItem(file)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.file_list.addItem(item)

    def set_slider_state(self, enabled, max_value=0):
        """设置进度条状态"""
        self.progress_slider.setEnabled(enabled)
        if enabled:
            self.progress_slider.setRange(0, max_value)
            self.progress_slider.setValue(0)
        else:
            self.progress_slider.setRange(0, 0)
            self.progress_slider.setValue(0)
            self.update_time_label(0, 0)
            
    def set_slider_value(self, value):
        """设置进度条值"""
        self.progress_slider.setValue(value)

    def update_time_label(self, current, total):
        """更新时间显示"""
        self.time_label.setText(
            f"{int(current//60)}:{int(current%60):02d} / "
            f"{int(total//60)}:{int(total%60):02d}"
        )