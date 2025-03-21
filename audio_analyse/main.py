import sys
from audio_processor import AudioProcessor, FileAudioProcessor
from visualizer.base_visualizer import BaseVisualizer
from visualizer.spectrum_layer import SpectrumLayer
from visualizer.peak_layer import PeakLayer

def main():
    if len(sys.argv) > 1:  # 文件模式
        audio_processor = FileAudioProcessor(sys.argv[1])
        audio_processor.start_stream()
    else:                  # 实时模式
        audio_processor = AudioProcessor()
    # 创建图层实例
    spectrum_layer = SpectrumLayer()
    peak_layer = PeakLayer()

    visualizer = BaseVisualizer(audio_processor, layers=[spectrum_layer, peak_layer])
    visualizer.start_animation()
    
    # 文件模式需要显式清理
    if isinstance(audio_processor, FileAudioProcessor):
        audio_processor.cleanup()

if __name__ == "__main__":
    main()