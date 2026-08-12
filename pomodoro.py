# -*- coding: utf-8 -*-
"""桌面番茄钟 - Python + Tkinter

功能：
  - 工作/短休/长休循环（默认 25/5/15，每 4 轮一次长休）
  - 计时结束声音 + 弹窗提醒
  - 今日完成统计（番茄数、专注分钟，持久化保存，每日自动重置）
  - 自定义工作/短休/长休时长与长休周期数

快捷键：
  - 空格  开始 / 暂停
  - R     重置当前阶段
  - S     跳过当前阶段
"""

import json
import sys
import threading
import traceback
from pathlib import Path
from datetime import date

import tkinter as tk
from tkinter import messagebox

try:
    import winsound
    HAS_SOUND = True
except ImportError:  # 非 Windows 平台
    HAS_SOUND = False

# 崩溃日志：pythonw 无控制台时，把未捕获异常写入 crash.log，便于排查闪退
_LOG = Path(__file__).resolve().parent / "crash.log"


def _excepthook(exc_type, exc, tb):
    msg = "".join(traceback.format_exception(exc_type, exc, tb))
    if sys.stderr is not None:
        try:
            sys.stderr.write(msg)
            sys.stderr.flush()
        except Exception:
            pass
    else:
        try:
            with open(_LOG, "w", encoding="utf-8") as f:
                f.write(msg)
        except Exception:
            pass


sys.excepthook = _excepthook

# 数据文件放在脚本同目录
DATA_FILE = Path(__file__).resolve().parent / "pomodoro_data.json"

DEFAULTS = {
    "durations": {"work": 25, "short_break": 5, "long_break": 15},
    "cycles_per_long": 4,
}

ACCENT = {
    "work": "#C9634B",        # 赤陶橘（专注）
    "short_break": "#7C9A83", # 鼠尾草绿（短休）
    "long_break": "#6E8FAE",  # 雾霾蓝（长休）
}
LABEL = {
    "work": "专注中",
    "short_break": "短休息",
    "long_break": "长休息",
}
BG = "#EDE6DC"        # 暖米色背景
CARD = "#FBF8F2"      # 卡片 / 按钮
HOVER = "#E3DACD"     # 次按钮按下态
DIM = "#D6CBBB"       # 未点亮圆点
TEXT = "#4A4038"      # 暖深棕主文字
SUB = "#8C7F73"       # 次要文字


# ---------------------------------------------------------------- 数据层
def load_data():
    if DATA_FILE.exists():
        try:
            raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
    else:
        raw = {}

    durations = {**DEFAULTS["durations"], **(raw.get("durations") or {})}
    cycles = raw.get("cycles_per_long", DEFAULTS["cycles_per_long"])
    stats = raw.get("stats") or {}

    today = date.today().isoformat()
    if stats.get("date") != today:
        # 新的一天：统计与本轮计数都归零
        stats = {"date": today, "pomodoros": 0, "focus_minutes": 0}
        work_completed = 0
    else:
        work_completed = raw.get("work_completed", 0)

    return {
        "durations": durations,
        "cycles_per_long": cycles,
        "stats": stats,
        "work_completed": work_completed,
    }


def save_data(data):
    try:
        DATA_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def play_chime():
    """在后台线程播放一段提示音，不阻塞 UI。"""
    if not HAS_SOUND:
        return

    def _play():
        try:
            for freq, dur in [(880, 160), (1175, 160), (1568, 320)]:
                winsound.Beep(freq, dur)
        except Exception:
            pass

    threading.Thread(target=_play, daemon=True).start()


# ---------------------------------------------------------------- 界面层
class PomodoroApp:
    def __init__(self, root):
        self.root = root
        self.data = load_data()
        self.phase = "work"
        self.remaining = self.dur_seconds("work")
        self.running = False
        self.after_id = None

        self._build_ui()
        self._refresh()

    # ---- 工具方法 ----
    def dur_seconds(self, phase):
        return self.data["durations"][phase] * 60

    def cycles(self):
        return self.data["cycles_per_long"]

    def work_done(self):
        return self.data["work_completed"]

    def break_after_work(self):
        wc = self.work_done()
        if wc > 0 and wc % self.cycles() == 0:
            return "long_break"
        return "short_break"

    # ---- 计时控制 ----
    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.start()

    def start(self):
        if self.running or self.remaining <= 0:
            return
        self.running = True
        self._refresh()
        self.after_id = self.root.after(1000, self._tick)

    def pause(self):
        self.running = False
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        self._refresh()

    def reset(self):
        self.pause()
        self.remaining = self.dur_seconds(self.phase)
        self._refresh()

    def skip(self):
        self.pause()
        nxt = self.break_after_work() if self.phase == "work" else "work"
        self.phase = nxt
        self.remaining = self.dur_seconds(nxt)
        self._refresh()

    def select_phase(self, phase):
        """手动切换到指定模式（不计入统计，相当于跳转到该阶段并重置）。"""
        self.pause()
        self.phase = phase
        self.remaining = self.dur_seconds(phase)
        self._refresh()

    def _tick(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self.remaining = 0
            self._refresh()
            self._complete_phase()
            return
        self._refresh()
        self.after_id = self.root.after(1000, self._tick)

    def _record_work(self):
        today = date.today().isoformat()
        if self.data["stats"].get("date") != today:
            self.data["stats"] = {"date": today, "pomodoros": 0, "focus_minutes": 0}
            self.data["work_completed"] = 0
        self.data["stats"]["pomodoros"] += 1
        self.data["stats"]["focus_minutes"] += self.data["durations"]["work"]
        self.data["work_completed"] = self.data.get("work_completed", 0) + 1
        save_data(self.data)

    def _complete_phase(self):
        self.pause()
        play_chime()
        finished = self.phase
        if finished == "work":
            self._record_work()
            nxt = self.break_after_work()
        else:
            nxt = "work"
        self.phase = nxt
        self.remaining = self.dur_seconds(nxt)
        self._refresh()

        if finished == "work":
            msg = f"专注完成！开始{LABEL[nxt]}吧（{self.data['durations'][nxt]} 分钟）。"
        else:
            msg = f"{LABEL[finished]}结束，准备开始下一轮专注。"
        self.root.update_idletasks()
        messagebox.showinfo("时间到", msg, parent=self.root)

    # ---- 界面构建 ----
    def _btn(self, parent, text, command, primary=False):
        btn = tk.Button(
            parent, text=text, command=command,
            font=("Microsoft YaHei", 12), width=8,
            relief="flat", bd=0, cursor="hand2", takefocus=0,
            activeforeground="#ffffff",
        )
        if primary:
            btn.configure(fg="#ffffff", activebackground=ACCENT[self.phase])
        else:
            btn.configure(bg=CARD, fg=TEXT, activebackground=HOVER)
        return btn

    def _build_ui(self):
        self.root.title("番茄钟")
        self.root.configure(bg=BG)
        self.root.geometry("380x560")
        self.root.minsize(360, 540)

        tk.Label(self.root, text="🍅 番茄钟", font=("Microsoft YaHei", 18, "bold"),
                 bg=BG, fg=TEXT).pack(pady=(22, 10))

        # 模式选择：专注 / 短休息 / 长休息
        sel = tk.Frame(self.root, bg=CARD, padx=6, pady=5)
        sel.pack(pady=(0, 12))
        self.sel_buttons = {}
        for key in ("work", "short_break", "long_break"):
            b = tk.Button(sel, text=LABEL[key], font=("Microsoft YaHei", 11, "bold"),
                          relief="flat", bd=0, cursor="hand2", takefocus=0,
                          padx=16, pady=6,
                          command=lambda k=key: self.select_phase(k))
            b.pack(side="left", padx=3)
            self.sel_buttons[key] = b

        self.time_label = tk.Label(self.root, text="25:00",
                                   font=("Consolas", 72, "bold"),
                                   bg=BG, fg=ACCENT["work"])
        self.time_label.pack(pady=(2, 2))

        self.dots = tk.Canvas(self.root, width=140, height=20, bg=BG, highlightthickness=0)
        self.dots.pack(pady=(2, 14))

        btn_frame = tk.Frame(self.root, bg=BG)
        btn_frame.pack(pady=4)
        self.start_btn = self._btn(btn_frame, "开始", self.toggle, primary=True)
        self.start_btn.grid(row=0, column=0, padx=6)
        self.reset_btn = self._btn(btn_frame, "重置", self.reset)
        self.reset_btn.grid(row=0, column=1, padx=6)
        self.skip_btn = self._btn(btn_frame, "跳过", self.skip)
        self.skip_btn.grid(row=0, column=2, padx=6)

        self.stats_label = tk.Label(self.root, text="", font=("Microsoft YaHei", 11),
                                    bg=BG, fg=SUB)
        self.stats_label.pack(pady=(20, 2))

        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(side="bottom", fill="x", pady=16, padx=16)
        self.dur_label = tk.Label(bottom, text="", font=("Microsoft YaHei", 10),
                                  bg=BG, fg=SUB)
        self.dur_label.pack(side="left")
        tk.Button(bottom, text="⚙ 设置", font=("Microsoft YaHei", 10),
                  command=self.open_settings, relief="flat", bd=0,
                  bg=CARD, fg=TEXT, activebackground=HOVER,
                  cursor="hand2", takefocus=0, padx=8, pady=2).pack(side="right")

        self.root.bind("<space>", lambda e: (self.toggle(), "break")[1])
        self.root.bind("r", lambda e: self.reset())
        self.root.bind("R", lambda e: self.reset())
        self.root.bind("s", lambda e: self.skip())
        self.root.bind("S", lambda e: self.skip())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _refresh(self):
        m, s = divmod(self.remaining, 60)
        accent = ACCENT[self.phase]
        self.time_label.config(text=f"{m:02d}:{s:02d}", fg=accent)
        # 模式选择条：高亮当前阶段
        for key, b in self.sel_buttons.items():
            if key == self.phase:
                b.configure(bg=ACCENT[key], fg="#ffffff", activebackground=ACCENT[key])
            else:
                b.configure(bg=CARD, fg=SUB, activebackground=HOVER)
        self.start_btn.config(
            text="暂停" if self.running else "开始",
            bg=accent, activebackground=accent,
        )

        # 周期进度圆点
        self.dots.delete("all")
        n = self.cycles()
        filled = self.cycles() if self.phase == "long_break" else (self.work_done() % self.cycles())
        r = 7
        spacing = 26
        startx = 70 - (n - 1) * spacing / 2
        for i in range(n):
            x = startx + i * spacing
            color = ACCENT["work"] if i < filled else DIM
            self.dots.create_oval(x - r, 10 - r, x + r, 10 + r, fill=color, outline="")

        pomo = self.data["stats"]["pomodoros"]
        focus = self.data["stats"]["focus_minutes"]
        self.stats_label.config(text=f"今日：{pomo} 个番茄 · {focus} 分钟专注")

        d = self.data["durations"]
        self.dur_label.config(
            text=f"工作 {d['work']} · 短休 {d['short_break']} · 长休 {d['long_break']}"
        )
        self.root.title(f"{m:02d}:{s:02d} · {LABEL[self.phase]} | 番茄钟")

    # ---- 设置对话框 ----
    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.configure(bg=BG)
        win.geometry("320x300")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        fields = [
            ("工作时长（分钟）", "work"),
            ("短休息（分钟）", "short_break"),
            ("长休息（分钟）", "long_break"),
            ("长休息周期数", "cycles_per_long"),
        ]
        vars_ = {}
        for i, (text, key) in enumerate(fields):
            tk.Label(win, text=text, bg=BG, fg=TEXT,
                     font=("Microsoft YaHei", 11)).grid(row=i, column=0, padx=16, pady=14, sticky="e")
            val = self.data["cycles_per_long"] if key == "cycles_per_long" else self.data["durations"][key]
            v = tk.IntVar(value=val)
            tk.Spinbox(win, from_=1, to=180, width=5, textvariable=v,
                       font=("Microsoft YaHei", 11)).grid(row=i, column=1, padx=16, pady=14)
            vars_[key] = v

        def apply():
            try:
                new = {}
                for key in ("work", "short_break", "long_break"):
                    val = int(vars_[key].get())
                    if val < 1:
                        raise ValueError
                    new[key] = val
                c = int(vars_["cycles_per_long"].get())
                if c < 1:
                    raise ValueError
            except ValueError:
                messagebox.showerror("无效输入", "请输入大于 0 的整数。", parent=win)
                return

            self.data["durations"].update(new)
            self.data["cycles_per_long"] = c
            save_data(self.data)
            if not self.running:
                self.remaining = self.dur_seconds(self.phase)
            self._refresh()
            win.destroy()

        tk.Button(win, text="保存", command=apply, font=("Microsoft YaHei", 12),
                  width=8, relief="flat", bd=0, bg=ACCENT["work"], fg="#ffffff",
                  activebackground=ACCENT["work"], cursor="hand2").grid(
            row=len(fields), column=0, columnspan=2, pady=18)

    def _on_close(self):
        save_data(self.data)
        self.root.destroy()


def main():
    # Windows 高 DPI 适配，让界面更清晰
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.report_callback_exception = _excepthook
    PomodoroApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
