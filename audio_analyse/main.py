# main.py
import sys
from audio_processor import AudioProcessor, FileAudioProcessor
from visualizer.base_visualizer import BaseVisualizer
from visualizer.spectrum_curve_layer import SpectrumCurveLayer
from visualizer.peak_layer import PeakLayer
from visualizer.melody_layer import MelodyLayer

def main():
    if len(sys.argv) > 1:  # 文件模式
        audio_processor = FileAudioProcessor(sys.argv[1])
        audio_processor.start_stream()
    else:                  # 实时模式
        audio_processor = AudioProcessor()

    visualizer = BaseVisualizer(audio_processor, layers=[SpectrumCurveLayer(), PeakLayer(), MelodyLayer()])
    visualizer.start_animation()
    
    # 文件模式需要显式清理
    if isinstance(audio_processor, FileAudioProcessor):
        audio_processor.cleanup()

if __name__ == "__main__":
    main()