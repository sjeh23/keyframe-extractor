#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
关键帧提取器 v2 — GUI 版
带货视频抽关键帧，去重后输出
"""
import os, sys, json, subprocess, threading, shutil, time, traceback
from pathlib import Path

# ---- 错误日志 ----
ERROR_LOG = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), 'kf_error.log')
def log_error(msg):
    with open(ERROR_LOG, 'a', encoding='utf-8') as f:
        f.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {msg}\n')

try:
    # ---- 查找内置 ffmpeg ----
    def _find_ffmpeg():
        if getattr(sys, 'frozen', False):
            base = sys._MEIPASS
        else:
            base = os.path.dirname(os.path.abspath(__file__))
        for name in ('ffmpeg.exe', 'ffmpeg'):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                return path
        exe_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        for name in ('ffmpeg.exe', 'ffmpeg'):
            path = os.path.join(exe_dir, name)
            if os.path.isfile(path):
                return path
        return 'ffmpeg'

    FFMPEG = _find_ffmpeg()
    log_error(f'ffmpeg path: {FFMPEG}')
    FFPROBE = FFMPEG.replace('ffmpeg.exe', 'ffprobe.exe').replace('ffmpeg', 'ffprobe')
    if FFPROBE == FFMPEG:
        FFPROBE = 'ffprobe'

    # ---- 核心功能 ----
    def get_video_info(video_path):
        try:
            r = subprocess.run([FFPROBE, '-v', 'quiet', '-print_format', 'json',
                                '-show_format', '-show_streams', video_path],
                               capture_output=True, text=True, timeout=30)
            data = json.loads(r.stdout)
            fmt = data.get('format', {})
            dur = float(fmt.get('duration', 0))
            for s in data.get('streams', []):
                if s['codec_type'] == 'video':
                    fps_str = s.get('r_frame_rate', '')
                    fps = eval(fps_str) if '/' in fps_str else float(fps_str)
                    return {'duration': dur, 'width': s.get('width'),
                            'height': s.get('height'), 'fps': fps}
        except Exception as e:
            return {'duration': 0, 'error': str(e)}

    def extract_frames(video_path, output_dir, method, scene_threshold, uniform_rate):
        os.makedirs(output_dir, exist_ok=True)
        if method in ('scene', 'both'):
            subprocess.run([FFMPEG, '-i', video_path,
                            '-vf', f"select='gt(scene,{scene_threshold})'",
                            '-vsync', 'vfr',
                            os.path.join(output_dir, 'scene_%04d.jpg')],
                           capture_output=True, timeout=300)
        if method in ('uniform', 'both'):
            subprocess.run([FFMPEG, '-i', video_path,
                            '-vf', f'fps={uniform_rate}',
                            os.path.join(output_dir, 'uniform_%04d.jpg')],
                           capture_output=True, timeout=300)

    def remove_small(output_dir, min_size=5000):
        for f in os.listdir(output_dir):
            p = os.path.join(output_dir, f)
            if os.path.isfile(p) and os.path.getsize(p) < min_size:
                os.remove(p)

    def deduplicate(output_dir, threshold):
        from PIL import Image
        import imagehash
        frames = sorted([f for f in os.listdir(output_dir)
                         if f.lower().endswith(('.jpg', '.jpeg', '.png'))])
        if not frames:
            return 0, []
        hashes = []
        for f in frames:
            try:
                img = Image.open(os.path.join(output_dir, f))
                h = imagehash.average_hash(img, hash_size=8)
                hashes.append((f, h, os.path.getsize(os.path.join(output_dir, f))))
            except:
                pass
        used = set()
        groups = []
        for i, (f1, h1, s1) in enumerate(hashes):
            if i in used: continue
            group = [i]
            used.add(i)
            for j, (f2, h2, s2) in enumerate(hashes):
                if j in used: continue
                if (h1 - h2) <= threshold:
                    group.append(j)
                    used.add(j)
            best = max(group, key=lambda x: hashes[x][2])
            groups.append(hashes[best][0])
            for idx in group:
                if idx != best:
                    p = os.path.join(output_dir, hashes[idx][0])
                    if os.path.exists(p): os.remove(p)
        groups.sort()
        for i, old in enumerate(groups):
            old_p = os.path.join(output_dir, old)
            new_p = os.path.join(output_dir, f'keyframe_{i+1:04d}.jpg')
            if old_p != new_p: os.rename(old_p, new_p)
        # 获取文件列表用于结果展示
        result_files = []
        for f in sorted(os.listdir(output_dir)):
            if f.lower().endswith('.jpg'):
                p = os.path.join(output_dir, f)
                result_files.append((f, os.path.getsize(p)))
        result_files.sort(key=lambda x: x[1], reverse=True)
        return len(groups), result_files

    # ---- GUI ----
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    class App:
        def __init__(self):
            self.root = tk.Tk()
            self.root.title('关键帧提取器 v2')
            self.root.geometry('680x580')
            self.root.resizable(False, False)
            self.root.configure(bg='#f5f5f5')

            self.video_path = ''
            self.running = False

            self._build_ui()
            # 错误时退出，但记录日志
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        def _on_close(self):
            self.root.destroy()

        def _build_ui(self):
            # 标题
            tk.Label(self.root, text='🎬 关键帧提取器', font=('Arial', 18, 'bold'),
                     bg='#f5f5f5', fg='#333').pack(pady=(20, 2))
            tk.Label(self.root, text='从带货视频中自动提取关键帧', font=('Arial', 10),
                     bg='#f5f5f5', fg='#888').pack(pady=(0, 12))

            # 视频文件
            f1 = tk.Frame(self.root, bg='#f5f5f5')
            f1.pack(fill='x', padx=30, pady=4)
            tk.Label(f1, text='视频文件:', font=('Arial', 10), bg='#f5f5f5',
                     width=10, anchor='w').pack(side='left')
            self.video_entry = tk.Entry(f1, font=('Arial', 10), bg='white', relief='solid', bd=1)
            self.video_entry.pack(side='left', fill='x', expand=True, ipady=2)
            tk.Button(f1, text='浏览…', command=self._browse_video,
                      font=('Arial', 9), bg='#e0e0e0', relief='flat', padx=10).pack(side='left', padx=(6,0))

            self.info_label = tk.Label(self.root, text='', font=('Arial', 9),
                                        bg='#f5f5f5', fg='#666')
            self.info_label.pack(anchor='w', padx=30, pady=(2, 6))

            # 参数
            pf = tk.Frame(self.root, bg='white', relief='solid', bd=1)
            pf.pack(fill='x', padx=30, pady=4)
            tk.Label(pf, text='⚙ 参数设置', font=('Arial', 11, 'bold'),
                     bg='white', fg='#333').pack(anchor='w', padx=12, pady=(8, 2))

            # 抽帧方式
            self.method_var = tk.StringVar(value='both')
            r1 = tk.Frame(pf, bg='white')
            r1.pack(fill='x', padx=12, pady=3)
            tk.Label(r1, text='抽帧方式:', bg='white', width=12, anchor='w').pack(side='left')
            for text, val in [('场景检测', 'scene'), ('均匀抽帧', 'uniform'), ('两者结合', 'both')]:
                tk.Radiobutton(r1, text=text, variable=self.method_var, value=val,
                              bg='white').pack(side='left', padx=(0, 10))

            # 场景敏感度
            r2 = tk.Frame(pf, bg='white')
            r2.pack(fill='x', padx=12, pady=3)
            tk.Label(r2, text='场景敏感度:', bg='white', width=12, anchor='w').pack(side='left')
            self.scene_var = tk.DoubleVar(value=0.15)
            tk.Scale(r2, from_=0.05, to=0.5, resolution=0.05, orient='horizontal',
                    variable=self.scene_var, length=200, bg='white',
                    showvalue=True, highlightthickness=0).pack(side='left')
            tk.Label(r2, text='(低=多帧)', bg='white', fg='#999',
                    font=('Arial', 8)).pack(side='left', padx=(6,0))

            # 每秒取帧
            r3 = tk.Frame(pf, bg='white')
            r3.pack(fill='x', padx=12, pady=3)
            tk.Label(r3, text='每秒取帧:', bg='white', width=12, anchor='w').pack(side='left')
            self.rate_var = tk.DoubleVar(value=1.0)
            tk.Scale(r3, from_=0.2, to=3.0, resolution=0.2, orient='horizontal',
                    variable=self.rate_var, length=200, bg='white',
                    showvalue=True, highlightthickness=0).pack(side='left')
            tk.Label(r3, text='fps', bg='white', fg='#999',
                    font=('Arial', 8)).pack(side='left', padx=(6,0))

            # 去重阈值
            r4 = tk.Frame(pf, bg='white')
            r4.pack(fill='x', padx=12, pady=3)
            tk.Label(r4, text='去重阈值:', bg='white', width=12, anchor='w').pack(side='left')
            self.thresh_var = tk.IntVar(value=6)
            tk.Scale(r4, from_=1, to=20, orient='horizontal',
                    variable=self.thresh_var, length=200, bg='white',
                    showvalue=True, highlightthickness=0).pack(side='left')
            tk.Label(r4, text='(小=去重严)', bg='white', fg='#999',
                    font=('Arial', 8)).pack(side='left', padx=(6,0))

            # 输出目录
            f2 = tk.Frame(self.root, bg='#f5f5f5')
            f2.pack(fill='x', padx=30, pady=6)
            tk.Label(f2, text='输出目录:', font=('Arial', 10), bg='#f5f5f5',
                     width=10, anchor='w').pack(side='left')
            self.out_entry = tk.Entry(f2, font=('Arial', 10), bg='white', relief='solid', bd=1)
            self.out_entry.pack(side='left', fill='x', expand=True, ipady=2)
            tk.Button(f2, text='选择…', command=self._browse_output,
                      font=('Arial', 9), bg='#e0e0e0', relief='flat', padx=10).pack(side='left', padx=(6,0))

            # 按钮
            self.btn_frame = tk.Frame(self.root, bg='#f5f5f5')
            self.btn_frame.pack(pady=8)
            self.start_btn = tk.Button(self.btn_frame, text='🚀 开始提取',
                                       font=('Arial', 13, 'bold'),
                                       bg='#2563eb', fg='white', relief='flat',
                                       padx=28, pady=8, command=self._start_extract)
            self.start_btn.pack()

            # 状态
            self.status_text = tk.Label(self.root, text='就绪', font=('Arial', 10),
                                         bg='#f5f5f5', fg='#555')
            self.status_text.pack()
            self.progress = ttk.Progressbar(self.root, length=500, mode='indeterminate')

            # 结果区
            self.result_text = tk.Text(self.root, font=('Arial', 10), bg='white',
                                        fg='#333', relief='solid', bd=1,
                                        height=8, state='disabled')
            self.result_text.pack(fill='both', expand=True, padx=30, pady=(6, 20))

        def _log_result(self, text):
            self.result_text.configure(state='normal')
            self.result_text.insert('end', text + '\n')
            self.result_text.see('end')
            self.result_text.configure(state='disabled')
            self.root.update_idletasks()

        def _browse_video(self):
            path = filedialog.askopenfilename(
                title='选择视频文件',
                filetypes=[('视频文件', '*.mp4 *.mov *.avi *.webm *.mkv'), ('所有文件', '*.*')])
            if path:
                self.video_path = path
                self.video_entry.delete(0, 'end')
                self.video_entry.insert(0, path)
                # 显示信息
                info = get_video_info(path)
                if info.get('error'):
                    self.info_label.config(text=info['error'], fg='red')
                else:
                    self.info_label.config(
                        text=f'⏱ {info["duration"]:.0f}s  |  📐 {info["width"]}×{info["height"]}  |  📊 {info["fps"]:.0f}fps',
                        fg='#666')
                # 自动输出目录
                default_out = os.path.join(os.path.dirname(path),
                                           f'frames_{Path(path).stem}')
                self.out_entry.delete(0, 'end')
                self.out_entry.insert(0, default_out)

        def _browse_output(self):
            path = filedialog.askdirectory(title='选择输出目录')
            if path:
                self.out_entry.delete(0, 'end')
                self.out_entry.insert(0, path)

        def _set_running(self, running):
            self.running = running
            if running:
                self.start_btn.config(text='⏳ 处理中…', state='disabled', bg='#93a3b8')
                self.progress.pack(pady=4)
                self.progress.start(10)
                self._log_result('开始处理…')
            else:
                self.start_btn.config(text='🚀 开始提取', state='normal', bg='#2563eb')
                self.progress.stop()
                self.progress.pack_forget()

        def _start_extract(self):
            if self.running:
                return
            video = self.video_entry.get().strip()
            output = self.out_entry.get().strip()
            if not video or not os.path.isfile(video):
                messagebox.showerror('错误', '请选择有效的视频文件')
                return
            if not output:
                messagebox.showerror('错误', '请选择输出目录')
                return

            self._set_running(True)
            scene_val = self.scene_var.get()
            rate_val = self.rate_var.get()
            thresh_val = self.thresh_var.get()
            method = self.method_var.get()
            start_clock = time.time()

            def run():
                try:
                    self.root.after(0, lambda: self._update_status('📷 正在抽帧…'))
                    if os.path.exists(output):
                        shutil.rmtree(output)
                    extract_frames(video, output, method, scene_val, rate_val)

                    self.root.after(0, lambda: self._update_status('🧹 清理无效帧…'))
                    remove_small(output)

                    self.root.after(0, lambda: self._update_status('🔍 去重中…'))
                    count, files = deduplicate(output, thresh_val)

                    elapsed = time.time() - start_clock
                    self.root.after(0, lambda: self._update_status(
                        f'✅ 完成！共 {count} 个关键帧（耗时 {elapsed:.0f} 秒）'))
                    self.root.after(0, lambda: self._show_results(output, count, files))
                    self.root.after(0, lambda: self._set_running(False))
                except Exception as e:
                    log_error(traceback.format_exc())
                    self.root.after(0, lambda: self._update_status(f'❌ 错误: {str(e)}'))
                    self.root.after(0, lambda: self._set_running(False))

            threading.Thread(target=run, daemon=True).start()

        def _update_status(self, msg):
            self.status_text.config(text=msg)
            self._log_result(msg)

        def _show_results(self, output_dir, count, files):
            self._log_result(f'\n📋 共 {count} 个关键帧，输出到:')
            self._log_result(f'   {output_dir}\n')
            for f, size in files[:15]:
                kb = size / 1024
                bar = '█' * min(int(kb / 5), 20)
                self._log_result(f'   {f}  {kb:5.0f}KB {bar}')
            if len(files) > 15:
                self._log_result(f'   … 还有 {len(files)-15} 帧')
            # 尝试打开文件夹
            try:
                os.startfile(output_dir)
            except:
                pass

        def run(self):
            try:
                self.root.mainloop()
            except Exception as e:
                log_error(f'GUI Error: {traceback.format_exc()}')

    if __name__ == '__main__':
        app = App()
        app.run()

except Exception as e:
    log_error(f'Startup Error: {traceback.format_exc()}')
    # 写错误到文件后，用 messagebox 显示
    try:
        import tkinter.messagebox
        tkinter.messagebox.showerror('启动失败', f'程序启动出错，详情见:\n{ERROR_LOG}')
    except:
        pass
    sys.exit(1)
