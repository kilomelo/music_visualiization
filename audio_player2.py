import os
import sys
import numpy as np
from PyQt5.QtWidgets import QApplication, QWidget, QPushButton, QVBoxLayout, QLabel, QMessageBox, QSlider
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from PyQt5.QtCore import Qt, QUrl, QTimer
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import librosa

class AudioPlayer(QWidget):
    def __init__(self, filename):
        super().__init__()
        self.setWindowTitle("Audio Player")
        self.setGeometry(100, 100, 2200, 800)  # Set initial window size to 2200x800
        
        self.mediaPlayer = QMediaPlayer()
        
        self.playButton = QPushButton("Play")
        self.pauseButton = QPushButton("Pause")
        self.nextSegmentButton = QPushButton("Next Segment")
        self.previousSegmentButton = QPushButton("Previous Segment")
        self.fileNameLabel = QLabel(filename)
        self.segmentInfoLabel = QLabel()

        layout = QVBoxLayout()
        self.setLayout(layout)

        self.filename = os.path.abspath(filename)
        print(f"Attempting to load file: {self.filename}")

        self.segment_duration = 5000  # Duration of each segment in milliseconds
        self.current_segment = 0

        self.playButton.clicked.connect(self.playCurrentSegment)
        self.pauseButton.clicked.connect(self.mediaPlayer.pause)
        self.nextSegmentButton.clicked.connect(self.nextSegment)
        self.previousSegmentButton.clicked.connect(self.previousSegment)

        # Add waveform plot and time slider
        self.fig = Figure()
        self.canvas = FigureCanvas(self.fig)
        self.ax = self.fig.add_subplot(111)
        self.timeSlider = QSlider(Qt.Horizontal)
        self.timeSlider.setRange(0, self.segment_duration)  # Set range for one segment

        layout.addWidget(self.fileNameLabel)
        layout.addWidget(self.segmentInfoLabel)
        layout.addWidget(self.canvas)
        layout.addWidget(self.timeSlider)
        layout.addWidget(self.playButton)
        layout.addWidget(self.pauseButton)
        layout.addWidget(self.nextSegmentButton)
        layout.addWidget(self.previousSegmentButton)

        self.waveformData, self.sample_rate = librosa.load(self.filename, sr=None)
        self.total_duration = len(self.waveformData) / self.sample_rate * 1000  # Convert to ms
        self.total_segments = int(np.ceil(self.total_duration / self.segment_duration))
        self.updateSegmentInfo()
        self.plotWaveform()

        self.mediaPlayer.positionChanged.connect(self.updatePosition)
        self.mediaPlayer.durationChanged.connect(self.setTotalDuration)
        self.timeSlider.sliderMoved.connect(self.setPosition)
        self.mediaPlayer.setMedia(QMediaContent(QUrl.fromLocalFile(self.filename)))

        # Timer for updating progress bar and waveform line at 60 fps
        self.updateTimer = QTimer(self)
        self.updateTimer.timeout.connect(self.updateProgress)
        self.updateTimer.start(17)  # Interval set to 17ms (approximately 60 fps)

    def plotWaveform(self):
        self.ax.clear()
        start_sample = int(self.current_segment * self.segment_duration * self.sample_rate / 1000)
        end_sample = int(min((self.current_segment + 1) * self.segment_duration * self.sample_rate / 1000, len(self.waveformData)))
        times = np.linspace(self.current_segment * self.segment_duration / 1000, 
                            min((self.current_segment + 1) * self.segment_duration / 1000, self.total_duration / 1000), 
                            num=end_sample - start_sample)
        segment_waveform = self.waveformData[start_sample:end_sample]
        self.ax.plot(times, segment_waveform)
        self.vline = self.ax.axvline(x=self.current_segment * self.segment_duration / 1000, color='r')  # Initialize vertical line at the start of the segment
        self.canvas.draw()

    def playCurrentSegment(self):
        if hasattr(self, 'total_duration'):
            start_position = self.current_segment * self.segment_duration
            end_position = min((self.current_segment + 1) * self.segment_duration, self.total_duration)
            self.timeSlider.setRange(0, self.segment_duration)
            self.timeSlider.setValue(start_position % self.segment_duration)
            self.mediaPlayer.setPosition(start_position)
            self.playTimer = QTimer(self)
            self.playTimer.timeout.connect(lambda: self.checkAndStop(end_position))
            self.playTimer.start(100)
            self.mediaPlayer.play()
            self.updateSegmentInfo()
            self.updateVlinePosition(start_position)

    def checkAndStop(self, end_position):
        if self.mediaPlayer.position() >= end_position:
            self.mediaPlayer.pause()
            self.playTimer.stop()

    def updatePosition(self, position):
        self.timeSlider.blockSignals(True)
        self.timeSlider.setValue(position % self.segment_duration)
        self.timeSlider.blockSignals(False)
        self.updateVlinePosition(position)

    def setTotalDuration(self, duration):
        self.total_duration = duration
        self.total_segments = int(np.ceil(self.total_duration / self.segment_duration))
        self.updateSegmentInfo()

    def nextSegment(self):
        self.current_segment = min(self.current_segment + 1, self.total_segments - 1)
        self.plotWaveform()  # Refresh waveform plot
        if self.mediaPlayer.state() == QMediaPlayer.PlayingState:
            self.playCurrentSegment()

    def previousSegment(self):
        self.current_segment = max(self.current_segment - 1, 0)
        self.plotWaveform()  # Refresh waveform plot
        if self.mediaPlayer.state() == QMediaPlayer.PlayingState:
            self.playCurrentSegment()

    def setPosition(self, position):
        self.mediaPlayer.setPosition(position + self.current_segment * self.segment_duration)

    def updateSegmentInfo(self):
        self.segmentInfoLabel.setText(f"当前段: {self.current_segment + 1}/{self.total_segments}")

    def updateVlinePosition(self, position):
        time_in_segment = position / 1000.0  # Convert ms to seconds for the plot
        if self.vline is not None:
            self.vline.set_xdata([time_in_segment])
        self.canvas.draw_idle()

    def updateProgress(self):
        """Update the progress bar and waveform line every 17ms."""
        position = self.mediaPlayer.position()
        self.updatePosition(position)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    player = AudioPlayer("sample.mp3")  # 替换为你的音频文件路径
    player.show()
    sys.exit(app.exec_())



