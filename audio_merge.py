import os
import sys
from pydub import AudioSegment
import argparse

def combine_mp3_with_silence(directory, output_file="combined.mp3", silence_duration=500):
    """
    将指定目录中的所有MP3文件拼接为一个文件，每个文件之间添加静音间隔
    
    参数:
    directory: 包含MP3文件的目录路径
    output_file: 输出文件名
    silence_duration: 静音间隔时长（毫秒），默认500ms=0.5s
    """
    
    # 检查目录是否存在
    if not os.path.exists(directory):
        print(f"错误: 目录 '{directory}' 不存在")
        return False
    
    # 获取目录中所有的mp3文件
    mp3_files = []
    for file in os.listdir(directory):
        if file.lower().endswith('.mp3'):
            mp3_files.append(os.path.join(directory, file))
    
    if not mp3_files:
        print(f"错误: 目录 '{directory}' 中没有找到MP3文件")
        return False
    
    # 按文件名排序（可选）
    mp3_files.sort()
    
    print(f"找到 {len(mp3_files)} 个MP3文件:")
    for i, file in enumerate(mp3_files, 1):
        print(f"  {i}. {os.path.basename(file)}")
    
    try:
        # 创建静音片段
        # 先加载第一个音频获取参数
        first_audio = AudioSegment.from_mp3(mp3_files[0])
        silence_segment = AudioSegment.silent(
            duration=silence_duration, 
            frame_rate=first_audio.frame_rate
        )
        
        # 开始拼接
        combined = AudioSegment.empty()
        
        for i, mp3_file in enumerate(mp3_files):
            print(f"正在处理: {os.path.basename(mp3_file)}...")
            
            # 加载音频文件
            audio = AudioSegment.from_mp3(mp3_file)
            
            # 如果是第一个文件，直接添加
            if i == 0:
                combined += audio
            else:
                # 先添加静音，再添加音频
                combined += silence_segment + audio
        
        # 导出合并后的文件
        print(f"正在导出到: {output_file}...")
        
        # 使用默认的MP3编码参数
        combined.export(
            output_file, 
            format="mp3",
            parameters=["-q:a", "2"]  # 中等质量 (0-9, 0最好)
        )
        
        # 输出统计信息
        total_duration = len(combined) / 1000
        print(f"✓ 完成! 总共时长: {total_duration:.2f}秒 ({total_duration/60:.2f}分钟)")
        
        # 如果输出文件存在，显示文件大小
        if os.path.exists(output_file):
            file_size = os.path.getsize(output_file) / (1024 * 1024)  # MB
            print(f"✓ 文件大小: {file_size:.2f} MB")
        
        return True
        
    except Exception as e:
        print(f"✗ 处理过程中发生错误: {e}")
        print("提示: 请确保ffmpeg在系统PATH中可用")
        return False

def main():
    """主函数，处理命令行参数"""
    parser = argparse.ArgumentParser(
        description='合并多个MP3文件并添加静音间隔',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python merge_mp3.py /path/to/audio/folder
  python merge_mp3.py /path/to/audio/folder -o my_mix.mp3
  python merge_mp3.py /path/to/audio/folder -s 300
  python merge_mp3.py /path/to/audio/folder -s 1000 -o output.mp3
        """
    )
    
    parser.add_argument(
        'directory', 
        help='包含MP3文件的目录路径'
    )
    
    parser.add_argument(
        '-o', '--output', 
        default='combined.mp3', 
        help='输出文件名 (默认: combined.mp3)'
    )
    
    parser.add_argument(
        '-s', '--silence', 
        type=int, 
        default=500,
        help='静音间隔时长(毫秒) (默认: 500ms = 0.5秒)'
    )
    
    # 如果未提供参数，显示帮助
    if len(sys.argv) == 1:
        parser.print_help()
        return
    
    args = parser.parse_args()
    
    # 验证参数
    if args.silence < 0:
        print("错误: 静音间隔时长不能为负数")
        return
    
    print("=" * 50)
    print(f"MP3合并工具")
    print(f"源目录: {args.directory}")
    print(f"输出文件: {args.output}")
    print(f"静音间隔: {args.silence}ms ({args.silence/1000:.1f}秒)")
    print("=" * 50)
    
    # 调用合并函数
    success = combine_mp3_with_silence(
        directory=args.directory,
        output_file=args.output,
        silence_duration=args.silence
    )
    
    if success:
        print("✓ MP3文件合并成功!")
    else:
        print("✗ MP3文件合并失败!")

if __name__ == "__main__":
    main()