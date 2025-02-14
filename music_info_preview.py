import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
from mpl_toolkits.mplot3d import Axes3D  # 导入 3D 绘图模块

def plot_3d_preview(csv_path):
    """
    以三维图表的方式预览 CSV 文件中的数据。

    参数:
        csv_path (str): CSV 文件路径。
    """
    # 读取 CSV 文件
    data = pd.read_csv(csv_path)

    # 提取数据
    time = data['Time (s)']
    pitch = data['Pitch (Hz)']
    loudness = data['Loudness (dB)']

    # 创建 3D 图表
    fig = plt.figure(figsize=(12, 8))
    ax = fig.add_subplot(111, projection='3d')

    # 绘制 3D 散点图
    scatter = ax.scatter(time, pitch, loudness, c=loudness, cmap='viridis', s=10)

    # 设置标题和标签
    ax.set_title('3D Preview of Pitch and Loudness Over Time')
    ax.set_xlabel('Time (s)')
    ax.set_ylabel('Pitch (Hz)')
    ax.set_zlabel('Loudness (dB)')

    # 添加颜色条
    cbar = fig.colorbar(scatter, ax=ax, pad=0.1)
    cbar.set_label('Loudness (dB)')

    # 显示图表
    plt.show()

def plot_2d_preview(csv_path):
    data = pd.read_csv(csv_path)

    # 提取数据
    time = data['Time (s)']
    pitch = data['Pitch (Hz)']
    loudness = data['Loudness (dB)']

    # # 创建图表
    # plt.figure(figsize=(12, 6))

    # # 绘制音高随时间变化的曲线，颜色表示响度
    # scatter = plt.scatter(time, pitch, c=loudness, cmap='viridis', s=10, edgecolor='none')
    plt.plot(time, pitch, c='gray', alpha=0.5, linewidth=0.5)  # 绘制灰色背景线
    scatter = plt.scatter(time, pitch, c=loudness, cmap='viridis', s=10, edgecolor='none')  # 叠加散点

    # 添加颜色条
    cbar = plt.colorbar(scatter)
    cbar.set_label('Loudness (dB)')

    # 设置标题和标签
    plt.title('Pitch and Loudness Over Time')
    plt.xlabel('Time (s)')
    plt.ylabel('Pitch (Hz)')

    # 显示图表
    plt.show()