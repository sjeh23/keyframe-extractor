#!/usr/bin/env python3
"""
关键帧提取器 — Keyframe Extractor v1
给带货视频抽关键帧，去重后输出

用法:
  python3 keyframe_extractor.py 视频.mp4
  python3 keyframe_extractor.py 视频.mp4 -o ./output_frames -s 0.15

参数:
  -o, --output    输出目录（默认: ./frames_视频名）
  -s, --scene     场景检测敏感度 0~1，越低帧越多（默认: 0.15）
  -m, --method    抽帧方式: scene=场景检测, uniform=均匀抽帧, both=两者结合（默认: both）
  -r, --rate      均匀抽帧每秒取几帧（默认: 1）
  -t, --threshold 感知哈希去重阈值 0~64，越小去重越严（默认: 6）
"""

import os
import sys
import argparse
import subprocess
import shutil
from pathlib import Path

try:
    from PIL import Image
    import imagehash
except ImportError:
    print("安装依赖: pip3 install Pillow imagehash")
    sys.exit(1)


def extract_frames(video_path, output_dir, method, scene_threshold, uniform_rate):
    """用 ffmpeg 抽帧"""
    os.makedirs(output_dir, exist_ok=True)
    
    cmds = []
    
    if method in ("scene", "both"):
        # 场景检测抽帧
        cmds.append([
            "ffmpeg", "-i", video_path,
            "-vf", f"select='gt(scene,{scene_threshold})'",
            "-vsync", "vfr",
            os.path.join(output_dir, "scene_%04d.jpg")
        ])
    
    if method in ("uniform", "both"):
        # 均匀抽帧
        cmds.append([
            "ffmpeg", "-i", video_path,
            "-vf", f"fps={uniform_rate}",
            os.path.join(output_dir, "uniform_%04d.jpg")
        ])
    
    for cmd in cmds:
        print(f"  ffmpeg {' '.join(cmd[3:])}")
        subprocess.run(cmd, capture_output=True, timeout=120)


def remove_small_images(output_dir, min_size=5000):
    """移除过小的文件（判断为无效帧）"""
    for f in os.listdir(output_dir):
        path = os.path.join(output_dir, f)
        if os.path.isfile(path) and os.path.getsize(path) < min_size:
            os.remove(path)
            print(f"  🗑 移除过小: {f}")


def deduplicate_frames(output_dir, threshold):
    """感知哈希去重"""
    frames = sorted([
        f for f in os.listdir(output_dir)
        if f.lower().endswith(('.jpg', '.jpeg', '.png'))
    ])
    if not frames:
        return
    
    hashes = []
    for f in frames:
        path = os.path.join(output_dir, f)
        try:
            img = Image.open(path)
            h = imagehash.average_hash(img, hash_size=8)
            hashes.append((f, h, os.path.getsize(path)))
        except Exception as e:
            print(f"  ⚠ 哈希失败 {f}: {e}")
    
    # 分组合并相似帧，保留每组最大的
    used = set()
    groups = []
    for i, (f1, h1, s1) in enumerate(hashes):
        if i in used:
            continue
        group_indices = [i]
        used.add(i)
        for j, (f2, h2, s2) in enumerate(hashes):
            if j in used:
                continue
            if (h1 - h2) <= threshold:
                group_indices.append(j)
                used.add(j)
        # 取文件最大的一帧
        best = max(group_indices, key=lambda x: hashes[x][2])
        groups.append(hashes[best][0])
        if len(group_indices) > 1:
            # 删掉同组其他帧
            for idx in group_indices:
                if idx != best:
                    path = os.path.join(output_dir, hashes[idx][0])
                    if os.path.exists(path):
                        os.remove(path)
    
    groups.sort()
    print(f"  去重: {len(hashes)} → {len(groups)} 帧")
    
    # 重命名成连续编号
    for i, old_name in enumerate(groups):
        old_path = os.path.join(output_dir, old_name)
        new_name = f"keyframe_{i+1:04d}.jpg"
        new_path = os.path.join(output_dir, new_name)
        if old_path != new_path:
            os.rename(old_path, new_path)
    
    return groups


def get_video_info(video_path):
    """读取视频信息"""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", "-show_streams", video_path],
            capture_output=True, text=True, timeout=30
        )
        import json
        data = json.loads(result.stdout)
        fmt = data.get("format", {})
        duration = float(fmt.get("duration", 0))
        
        for s in data.get("streams", []):
            if s["codec_type"] == "video":
                return {
                    "duration": duration,
                    "width": s.get("width"),
                    "height": s.get("height"),
                    "fps": s.get("r_frame_rate", ""),
                    "codec": s.get("codec_name", ""),
                }
    except Exception as e:
        return {"duration": 0, "error": str(e)}


def main():
    parser = argparse.ArgumentParser(
        description="关键帧提取器 — 从带货视频中抽取关键帧",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python3 keyframe_extractor.py demo.mp4
  python3 keyframe_extractor.py demo.mp4 -s 0.1 -o ./关键帧
  python3 keyframe_extractor.py demo.mp4 -m uniform -r 2
        """
    )
    parser.add_argument("video", help="输入视频文件路径")
    parser.add_argument("-o", "--output", help="输出目录（默认自动生成）")
    parser.add_argument("-s", "--scene", type=float, default=0.15,
                       help="场景检测敏感度 0~1（默认 0.15）")
    parser.add_argument("-m", "--method", choices=["scene", "uniform", "both"],
                       default="both", help="抽帧方式（默认 both）")
    parser.add_argument("-r", "--rate", type=float, default=1.0,
                       help="均匀抽帧：每秒取几帧（默认 1）")
    parser.add_argument("-t", "--threshold", type=int, default=6,
                       help="感知哈希去重阈值 0~64（默认 6）")
    
    args = parser.parse_args()
    
    if not os.path.isfile(args.video):
        print(f"❌ 文件不存在: {args.video}")
        sys.exit(1)
    
    # 输出目录
    video_name = Path(args.video).stem
    output_dir = args.output or f"./frames_{video_name}"
    
    print(f"\n{'='*50}")
    print(f"🎬 关键帧提取器")
    print(f"{'='*50}")
    
    # 视频信息
    info = get_video_info(args.video)
    if info.get("error"):
        print(f"⚠ {info['error']}")
    else:
        print(f"视频: {video_name}")
        print(f"时长: {info['duration']:.1f}s")
        print(f"分辨率: {info.get('width')}x{info.get('height')}")
        print(f"帧率: {info.get('fps')}")
    
    print(f"\n⚙ 参数:")
    print(f"  抽帧方式: {args.method}")
    print(f"  场景敏感度: {args.scene}")
    print(f"  均匀抽帧: {args.rate}fps")
    print(f"  去重阈值: {args.threshold}")
    
    # Step 1: 抽帧
    print(f"\n📷 Step 1: 抽帧 → {output_dir}")
    if os.path.exists(output_dir):
        shutil.rmtree(output_dir)
    extract_frames(args.video, output_dir, args.method, args.scene, args.rate)
    
    # Step 2: 移除过小文件
    print(f"\n🧹 Step 2: 移除无效帧")
    remove_small_images(output_dir)
    
    # Step 3: 去重
    print(f"\n🔍 Step 3: 感知哈希去重")
    groups = deduplicate_frames(output_dir, args.threshold)
    
    if groups:
        print(f"\n✅ 完成！共 {len(groups)} 个关键帧")
        print(f"   输出目录: {output_dir}")
        
        # 按大小排序展示
        frames = []
        for f in os.listdir(output_dir):
            path = os.path.join(output_dir, f)
            if os.path.isfile(path):
                frames.append((f, os.path.getsize(path)))
        frames.sort(key=lambda x: x[1], reverse=True)
        
        print(f"\n📋 帧列表（按信息量排序）:")
        for f, size in frames:
            kb = size / 1024
            bar = "█" * min(int(kb / 5), 20)
            print(f"   {f}  {kb:5.0f}KB {bar}")
    else:
        print("\n⚠ 未提取到任何关键帧，试试降低 -s 参数")


if __name__ == "__main__":
    main()
