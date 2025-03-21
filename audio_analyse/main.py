import sys
from audio_processor import AudioProcessor, FileAudioProcessor
from visualizer import SpectrumVisualizer

def main():
    if len(sys.argv) > 1:  # 文件模式
        audio_processor = FileAudioProcessor(sys.argv[1])
        audio_processor.start_stream()
    else:                  # 实时模式
        audio_processor = AudioProcessor()
    
    visualizer = SpectrumVisualizer(audio_processor)
    visualizer.start_animation()
    
    # 文件模式需要显式清理
    if isinstance(audio_processor, FileAudioProcessor):
        audio_processor.cleanup()

if __name__ == "__main__":
    main()