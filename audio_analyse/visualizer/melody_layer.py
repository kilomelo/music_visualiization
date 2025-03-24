# visualizer/melody_layer.py
import numpy as np
from matplotlib import cm
from config import COLORS, BASE_PARAMS, MELODY_LAYER_PARAMS
from visualizer.base_layer import BaseLayer

class MelodyLayer(BaseLayer):
    def __init__(self):
        self.times = []
        self.freqs = []
        self.volumes = []
        self.scatter = None
        self.ax = None
        self.time_window = MELODY_LAYER_PARAMS['time_window']

    def initialize(self, fig, position):
        self.ax = fig.add_axes(position, 
            frameon=False,  # 透明背景
            sharex=None, 
            sharey=None)
        self.ax.set_xscale('linear')
        self.ax.set_yscale('log')
        self.ax.set_xlim(-MELODY_LAYER_PARAMS['time_window'], 0)
        self.ax.set_ylim(*BASE_PARAMS['freq_range'])
        # 配置坐标轴样式
        self.ax.xaxis.set_label_position('top')
        self.ax.tick_params(axis='x', which='both', 
            bottom=False, top=True,
            labelbottom=False, labeltop=True)
        
        # 隐藏重复标签
        self.ax.yaxis.set_visible(False)
        self.scatter = self.ax.scatter(
            [], [], 
            c=[], 
            cmap=COLORS['melody_colormap'],
            vmin=MELODY_LAYER_PARAMS['volume_range'][0],
            vmax=MELODY_LAYER_PARAMS['volume_range'][1],
            alpha=MELODY_LAYER_PARAMS['alpha'],
            edgecolors='none',
            s=MELODY_LAYER_PARAMS['point_size'],
            zorder=0
        )        

    def process(self, chunk, data_protocol):
        current_time = data_protocol.current_time
        peaks = data_protocol.peaks
        volume = data_protocol.volume
        
        # 过滤无效时间
        if current_time <= 0:
            return

        # 时间窗口动态调整
        visible_start = current_time - self.time_window
        self.ax.set_xlim(visible_start, current_time)  # 保证最小值
        # 添加新数据点
        for i, (freq, db) in enumerate(peaks):
            if i == len(peaks) - 1 or \
                (db + MELODY_LAYER_PARAMS['peak_db_offset']) > MELODY_LAYER_PARAMS['main_peak_threshold'] * (peaks[i + 1][1] + MELODY_LAYER_PARAMS['peak_db_offset']):
                self.times.append(current_time)
                self.freqs.append(freq)
                self.volumes.append(volume)
                break

        # 限制数据存储量
        cutoff = current_time - self.time_window
        valid_indices = [i for i, t in enumerate(self.times) if t >= cutoff]
        if valid_indices:
            start_idx = valid_indices[0]
            self.times = self.times[start_idx:]
            self.freqs = self.freqs[start_idx:]
            self.volumes = self.volumes[start_idx:]
        else:
            self.times.clear()
            self.freqs.clear()
            self.volumes.clear()
        
    def draw(self, data_protocol):
        if not MELODY_LAYER_PARAMS['visible']: return []
        # 更新图形数据
        if self.times:
            self.scatter.set_offsets(np.column_stack([self.times, self.freqs]))
            self.scatter.set_array(np.array(self.volumes))
        else:
            self.scatter.set_offsets(np.empty((0, 2)))
            self.scatter.set_array(np.array([]))

        return [self.scatter]