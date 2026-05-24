# control_panel.py
import os
from datetime import datetime
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QGridLayout, QPushButton,
    QListWidget, QListWidgetItem, QSlider, QLabel, QCheckBox,
    QDoubleSpinBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView
)
from PyQt5.QtCore import Qt, pyqtSignal
from ui_widget.blink_btn import BlinkButton

class ControlPanel(QWidget):
    # 自定义信号
    file_selected = pyqtSignal(str)
    start_end_record_clicked = pyqtSignal()
    record_mode_clicked = pyqtSignal()
    reduce_noise_toggled = pyqtSignal(int)
    mute_playback_toggled = pyqtSignal(int)
    slider_released = pyqtSignal(int)
    slider_moved = pyqtSignal(int)
    slider_pressed = pyqtSignal()
    harmonic_analysis_requested = pyqtSignal(float, float)
    harmonic_analysis_range_changed = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._has_harmonic_results = False
        self._harmonic_results_dirty = False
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
        self.btn_start_end_record = BlinkButton("Start record")
        self.btn_record_mode = QPushButton("Record mode")

        # 勾选框
        self.toggle_reduce_noise = QCheckBox("Save the noise-reduced audio")
        self.toggle_mute_playback = QCheckBox("Mute playback")

        # 泛音列分析组件
        self.analysis_start = QDoubleSpinBox()
        self.analysis_end = QDoubleSpinBox()
        self.btn_analyze_harmonics = QPushButton("Analyze harmonics")
        self.btn_copy_harmonic_results = QPushButton("Copy results")
        self.analysis_status = QLabel("Load an audio file to analyze harmonics.")
        self.analysis_table = QTableWidget(5, 3)
        self._init_harmonic_analysis_widgets()
        
        # 文件列表
        self.file_list = QListWidget()
        self._init_list_style()
        
        # 布局结构
        layout.addWidget(self.progress_slider)
        layout.addWidget(self.time_label)
        layout.addWidget(self._create_btn_group())
        layout.addWidget(self._create_toggle_group())
        layout.addWidget(self._create_harmonic_analysis_group())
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
        layout.addWidget(self.btn_start_end_record)
        layout.addWidget(self.btn_record_mode)
        return btn_group
    
    def _create_toggle_group(self):
        """创建勾选框容器"""
        toggle_group = QWidget()
        layout = QVBoxLayout(toggle_group)
        layout.addWidget(self.toggle_reduce_noise)
        layout.addWidget(self.toggle_mute_playback)
        return toggle_group

    def _init_harmonic_analysis_widgets(self):
        for spinbox in (self.analysis_start, self.analysis_end):
            spinbox.setRange(0.0, 9999.0)
            spinbox.setDecimals(2)
            spinbox.setSingleStep(0.1)
            spinbox.setSuffix(" s")

        self.analysis_table.setHorizontalHeaderLabels(["H1", "H2", "H3"])
        self.analysis_table.setVerticalHeaderLabels([
            "Mean Hz", "Std Hz", "N", "Ratio", "Dev"
        ])
        self.analysis_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.analysis_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.analysis_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.analysis_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.analysis_table.setMinimumHeight(170)
        self._apply_harmonic_button_style()
        self.set_harmonic_analysis_enabled(False)
        self.btn_copy_harmonic_results.setEnabled(False)
        self.clear_harmonic_results()

    def _create_harmonic_analysis_group(self):
        group = QWidget()
        layout = QVBoxLayout(group)
        range_layout = QGridLayout()
        range_layout.addWidget(QLabel("Start"), 0, 0)
        range_layout.addWidget(self.analysis_start, 0, 1)
        range_layout.addWidget(QLabel("End"), 1, 0)
        range_layout.addWidget(self.analysis_end, 1, 1)
        layout.addLayout(range_layout)
        layout.addWidget(self.btn_analyze_harmonics)
        layout.addWidget(self.btn_copy_harmonic_results)
        layout.addWidget(self.analysis_status)
        layout.addWidget(self.analysis_table)
        return group

    def _connect_internal_signals(self):
        """内部信号连接"""
        self.file_list.itemDoubleClicked.connect(
            lambda item: self.file_selected.emit(item.text())
        )
        self.btn_start_end_record.clicked.connect(self.start_end_record_clicked)
        self.btn_record_mode.clicked.connect(self.record_mode_clicked)
        self.toggle_reduce_noise.stateChanged.connect(self.reduce_noise_toggled)
        self.toggle_mute_playback.stateChanged.connect(self.mute_playback_toggled)
        self.progress_slider.sliderReleased.connect(
            lambda: self.slider_released.emit(self.progress_slider.value())
        )
        self.progress_slider.sliderPressed.connect(self._on_slider_pressed)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)
        self.btn_analyze_harmonics.clicked.connect(
            lambda: self.harmonic_analysis_requested.emit(
                self.analysis_start.value(),
                self.analysis_end.value()
            )
        )
        self.btn_copy_harmonic_results.clicked.connect(self.copy_harmonic_results_to_clipboard)
        self.analysis_start.valueChanged.connect(self._emit_harmonic_range_changed)
        self.analysis_end.valueChanged.connect(self._emit_harmonic_range_changed)

    def update_button_state(self, is_file_mode, is_recording):
        """更新按钮状态"""
        print(f'update_button_state, is_file_mode: {is_file_mode}, is_recording: {is_recording}')
        self.btn_start_end_record.setEnabled(not is_file_mode)
        self.btn_record_mode.setEnabled(is_file_mode)
        self.toggle_mute_playback.setEnabled(is_file_mode)
        
        if is_recording:
            self.btn_start_end_record.setText("Recording, click to stop")
            self.btn_start_end_record.start_blink()
        else:
            self.btn_start_end_record.setText("Start record")
            self.btn_start_end_record.stop_blink()

    def _on_slider_pressed(self):
        self.slider_being_controlled = True
        self.slider_pressed.emit()

    def _on_slider_released(self):
        self.slider_being_controlled = False

    def _emit_harmonic_range_changed(self):
        self.set_harmonic_results_dirty(True)
        self.harmonic_analysis_range_changed.emit(
            self.analysis_start.value(),
            self.analysis_end.value()
        )
    # 公共接口
    def update_file_list(self):
        """更新文件列表"""
        self.file_list.clear()
        audio_files = [
            (f, os.path.getctime(f))  # 组成(文件名, 时间戳)元组
            for f in os.listdir('.')
            if f.lower().endswith(('.wav', '.mp3', '.ogg'))
        ]

        # 按时间戳降序排序（新文件在前）
        sorted_files = sorted(audio_files, key=lambda x: x[1], reverse=True)
        for file_name, _ in sorted_files:
            item = QListWidgetItem(file_name)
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

    def set_harmonic_analysis_enabled(self, enabled):
        self.analysis_start.setEnabled(enabled)
        self.analysis_end.setEnabled(enabled)
        self.btn_analyze_harmonics.setEnabled(enabled)

    def set_harmonic_analysis_range(self, total_seconds):
        total_seconds = max(float(total_seconds), 0.0)
        for spinbox in (self.analysis_start, self.analysis_end):
            spinbox.setMaximum(total_seconds)
        self.set_harmonic_analysis_values(0.0, total_seconds, mark_dirty=False)
        self.set_harmonic_analysis_enabled(total_seconds > 0)

    def set_harmonic_analysis_values(self, start_time, end_time, mark_dirty=True):
        self.analysis_start.blockSignals(True)
        self.analysis_end.blockSignals(True)
        self.analysis_start.setValue(start_time)
        self.analysis_end.setValue(end_time)
        self.analysis_start.blockSignals(False)
        self.analysis_end.blockSignals(False)
        if mark_dirty:
            self.set_harmonic_results_dirty(True)

    def clear_harmonic_results(self, status="No harmonic analysis yet."):
        self.analysis_status.setText(status)
        self._has_harmonic_results = False
        self.set_harmonic_results_dirty(False)
        self.btn_copy_harmonic_results.setEnabled(False)
        self.analysis_table.setHorizontalHeaderLabels(["H1", "H2", "H3"])
        for row in range(self.analysis_table.rowCount()):
            for col in range(self.analysis_table.columnCount()):
                self.analysis_table.setItem(row, col, QTableWidgetItem(""))

    def update_harmonic_results(self, analysis):
        base_freq = analysis.get('base_freq')
        base_text = f"Base: {base_freq:.3f} Hz, " if base_freq else ""
        self.analysis_status.setText(
            f"{base_text}Frames: {analysis['accepted_frame_count']} / {analysis['frame_count']}"
        )
        self._has_harmonic_results = True
        self.set_harmonic_results_dirty(False)
        self.btn_copy_harmonic_results.setEnabled(True)
        metric_rows = [
            ('mean_freq', lambda value: self._format_float(value, 3)),
            ('std_freq', lambda value: self._format_float(value, 3)),
            ('sample_count', str),
            ('ratio', lambda value: self._format_float(value, 6)),
            ('deviation_cents', lambda value: self._format_signed_float(value, 2, "c")),
        ]
        for col, result in enumerate(analysis['results']):
            reliable_marker = "" if result['is_reliable'] else "*"
            header_item = QTableWidgetItem(f"H{result['harmonic']}{reliable_marker}")
            self.analysis_table.setHorizontalHeaderItem(col, header_item)
            for row, (key, formatter) in enumerate(metric_rows):
                self.analysis_table.setItem(row, col, QTableWidgetItem(formatter(result[key])))

    def set_harmonic_analysis_status(self, status):
        self.analysis_status.setText(status)

    def copy_harmonic_results_to_clipboard(self):
        if not self._has_harmonic_results:
            return
        QApplication.clipboard().setText(self._build_harmonic_results_tsv())
        self.analysis_status.setText("Harmonic results copied to clipboard.")

    def _build_harmonic_results_tsv(self):
        rows = []
        header = [""]
        for col in range(self.analysis_table.columnCount()):
            item = self.analysis_table.horizontalHeaderItem(col)
            header.append(item.text() if item else "")
        rows.append(header)

        for row in range(self.analysis_table.rowCount()):
            header_item = self.analysis_table.verticalHeaderItem(row)
            values = [header_item.text() if header_item else ""]
            for col in range(self.analysis_table.columnCount()):
                item = self.analysis_table.item(row, col)
                values.append(item.text() if item else "")
            rows.append(values)

        return "\n".join("\t".join(values) for values in rows)

    def set_harmonic_results_dirty(self, dirty):
        self._harmonic_results_dirty = bool(dirty) and self._has_harmonic_results
        self._apply_harmonic_button_style()

    def _apply_harmonic_button_style(self):
        if self._harmonic_results_dirty:
            self.btn_analyze_harmonics.setStyleSheet("""
                QPushButton {
                    background-color: #B86B00;
                    color: white;
                    font-weight: bold;
                }
            """)
        else:
            self.btn_analyze_harmonics.setStyleSheet("")

    @staticmethod
    def _format_float(value, decimals):
        if value is None:
            return "-"
        return f"{value:.{decimals}f}"

    @staticmethod
    def _format_signed_float(value, decimals, suffix=""):
        if value is None:
            return "-"
        return f"{value:+.{decimals}f}{suffix}"
            
    def set_slider_value(self, value):
        """设置进度条值"""
        self.progress_slider.setValue(value)

    def update_time_label(self, current, total):
        """更新时间显示"""
        self.time_label.setText(
            f"{int(current//60)}:{int(current%60):02d} / "
            f"{int(total//60)}:{int(total%60):02d}"
        )
