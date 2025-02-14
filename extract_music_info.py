import librosa
import numpy as np
import csv
from tqdm import tqdm  # 导入 tqdm 库
from music_info_preview import plot_2d_preview, plot_3d_preview

def extract_pitch_and_loudness(audio_path, output_csv_path, frame_rate=60):
    """
    从音频文件中提取音高和响度信息，并保存到CSV文件。

    参数:
        audio_path (str): 音频文件路径。
        output_csv_path (str): 输出CSV文件路径。
        frame_rate (int): 每秒的帧数（默认50帧/秒）。
    """
    # 加载音频文件
    y, sr = librosa.load(audio_path, sr=None)

    # 根据帧率和采样率计算 hop_length
    hop_length = int(sr / frame_rate)

    # 设置 frame_length 为 hop_length 的两倍（常见做法）
    frame_length = hop_length * 2

    # 提取音高信息
    pitches, magnitudes = librosa.core.piptrack(y=y, sr=sr, n_fft=frame_length, hop_length=hop_length)
    pitch = []
    print("Extracting pitch information...")
    for t in tqdm(range(pitches.shape[1]), desc="Pitch Extraction"):
        index = magnitudes[:, t].argmax()
        pitch.append(pitches[index, t])

    # 提取响度信息
    S = np.abs(librosa.stft(y, n_fft=frame_length, hop_length=hop_length))
    loudness = librosa.amplitude_to_db(S, ref=np.max)
    loudness = np.mean(loudness, axis=0)  # 取平均值作为响度

    # 保存音高和响度信息到CSV文件
    print("Saving data to CSV...")
    with open(output_csv_path, mode='w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(["Time (s)", "Pitch (Hz)", "Loudness (dB)"])
        for i in tqdm(range(len(pitch)), desc="Saving Data"):
            time = i * hop_length / sr
            writer.writerow([time, pitch[i], loudness[i]])

    print(f"Data saved to {output_csv_path}")
    plot_3d_preview(output_csv_path)
    plot_2d_preview(output_csv_path)

# 使用示例
audio_path = 'sample1.mp3'  # 替换为你的音频文件路径
output_csv_path = 'output_data.csv'  # 输出文件路径
extract_pitch_and_loudness(audio_path, output_csv_path)