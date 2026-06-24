# Keyframe Extractor — 关键帧提取器

从带货视频中自动提取关键帧，去重后输出。

## 使用

```
keyframe_extractor.exe 视频.mp4
keyframe_extractor.exe 视频.mp4 -o ./输出目录 -s 0.15
```

## 参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `-o, --output` | 自动生成 | 输出目录 |
| `-s, --scene` | 0.15 | 场景检测敏感度(0~1)，越低帧越多 |
| `-m, --method` | both | 抽帧方式: scene/uniform/both |
| `-r, --rate` | 1 | 均匀抽帧每秒取几帧 |
| `-t, --threshold` | 6 | 去重阈值(0~64)，越小越严格 |

## 依赖

需系统安装 ffmpeg: https://ffmpeg.org/download.html
