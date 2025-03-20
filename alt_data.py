# 添加Name列
import pandas as pd
df = pd.read_csv('qxy.csv')
df.insert(0, 'Name', [f'Row{i}' for i in range(len(df))])
df.columns = ['Name','Time_s','Pitch_Hz','Loudness_dB']
df.to_csv('02241.csv', index=False)