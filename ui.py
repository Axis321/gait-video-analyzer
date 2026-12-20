"""Small Windows desktop interface for the OpenCV gait video pipeline."""
from __future__ import annotations

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


ROOT = Path(__file__).resolve().parent
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", ROOT))


class GaitApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Gait Video Analyzer")
        self.geometry("780x600")
        self.minsize(680, 520)
        self.configure(bg="#f3f6fa")
        self.video = tk.StringVar()
        self.output = tk.StringVar(value=str(APP_DIR / "output"))
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.running = False
        self._build()
        self.after(100, self._poll)

    def _build(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#f3f6fa")
        style.configure("TLabel", background="#f3f6fa", foreground="#1f2937", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"), foreground="#102a43")
        style.configure("Sub.TLabel", foreground="#526579")
        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 8))
        style.configure("Run.TButton", background="#1769aa", foreground="white", font=("Segoe UI", 10, "bold"))
        style.map("Run.TButton", background=[("active", "#0e548c"), ("disabled", "#9bb5ca")])

        main = ttk.Frame(self, padding=26)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="Gait Video Analyzer", style="Title.TLabel").pack(anchor="w")
        ttk.Label(main, text="Select a walking video to create an annotated video and measurement summary.", style="Sub.TLabel").pack(anchor="w", pady=(4, 22))

        card = ttk.Frame(main, padding=18, relief="solid")
        card.pack(fill="x")
        ttk.Label(card, text="INPUT VIDEO", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row = ttk.Frame(card)
        row.pack(fill="x", pady=(7, 14))
        self.video_entry = ttk.Entry(row, textvariable=self.video)
        self.video_entry.pack(side="left", fill="x", expand=True, ipady=6)
        ttk.Button(row, text="Browse…", command=self._pick_video).pack(side="left", padx=(8, 0))
        ttk.Label(card, text="OUTPUT FOLDER", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        row2 = ttk.Frame(card)
        row2.pack(fill="x", pady=(7, 0))
        ttk.Entry(row2, textvariable=self.output).pack(side="left", fill="x", expand=True, ipady=6)
        ttk.Button(row2, text="Choose…", command=self._pick_output).pack(side="left", padx=(8, 0))

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=16)
        self.run_button = ttk.Button(actions, text="Analyze video", style="Run.TButton", command=self._run)
        self.run_button.pack(side="left")
        self.open_button = ttk.Button(actions, text="Open output folder", command=self._open_output, state="disabled")
        self.open_button.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(actions, mode="indeterminate", length=140)
        self.progress.pack(side="right", padx=(12, 0))
        self.status = ttk.Label(actions, text="Ready")
        self.status.pack(side="right")

        ttk.Label(main, text="RESULT", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 6))
        self.result = tk.Text(main, height=10, wrap="word", bg="#ffffff", fg="#263746", relief="solid", borderwidth=1,
                              font=("Consolas", 10), padx=12, pady=10, state="disabled")
        self.result.pack(fill="both", expand=True)
        ttk.Label(main, text="ESTIMATED GAIT PHASE OCCUPANCY", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(12, 5))
        self.phase_chart = tk.Canvas(main, height=115, bg="white", highlightthickness=1, highlightbackground="#d4dde7")
        self.phase_chart.pack(fill="x")
        self.phase_chart.bind("<Configure>", lambda _event: self._redraw_phase_chart())
        self.phase_summary: dict = {}
        ttk.Label(main, text="2D video measurements are affected by camera angle and visibility; they are not a clinical assessment.", style="Sub.TLabel").pack(anchor="w", pady=(12, 0))

    def _pick_video(self) -> None:
        path = filedialog.askopenfilename(title="Choose a walking video", filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")])
        if path:
            self.video.set(path)
            if self.output.get() == str(APP_DIR / "output"):
                self.output.set(str(APP_DIR / "output" / Path(path).stem))

    def _pick_output(self) -> None:
        path = filedialog.askdirectory(title="Choose output folder")
        if path:
            self.output.set(path)

    def _run(self) -> None:
        video = Path(self.video.get())
        if not video.is_file():
            messagebox.showerror("Choose a video", "Select a valid video file first.")
            return
        out = Path(self.output.get())
        self.running = True
        self.run_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.progress.start(12)
        self.status.configure(text="Analyzing…")
        self._set_result("Reading video and detecting pose landmarks…\n")
        self.phase_summary = {}
        self._redraw_phase_chart()
        threading.Thread(target=self._worker, args=(video, out), daemon=True).start()

    def _worker(self, video: Path, out: Path) -> None:
        if getattr(sys, "frozen", False):
            model = RESOURCE_DIR / "models" / "pose_landmarker_lite.task"
            command = [sys.executable, "--run-analysis", str(video), "--out", str(out), "--model", str(model), "--no-display"]
        else:
            command = [sys.executable, str(ROOT / "gait_cv.py"), str(video), "--out", str(out), "--no-display"]
        try:
            proc = subprocess.run(command, cwd=APP_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.messages.put(("done", json.dumps({"code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "summary": str(out / f"{video.stem}_summary.json")})))
        except Exception as exc:  # surface launch errors in the window
            self.messages.put(("error", str(exc)))

    def _poll(self) -> None:
        try:
            while True:
                kind, value = self.messages.get_nowait()
                self.progress.stop()
                self.running = False
                self.run_button.configure(state="normal")
                if kind == "error":
                    self.status.configure(text="Could not start")
                    self._set_result(value)
                    continue
                payload = json.loads(value)
                if payload["code"] != 0:
                    self.status.configure(text="Analysis failed")
                    self._set_result(payload["stderr"] or payload["stdout"] or "Analysis failed without an error message.")
                    continue
                summary = json.loads(Path(payload["summary"]).read_text(encoding="utf-8"))
                lines = [f"Analysis complete · {summary['duration_seconds']:.1f} seconds · {summary['frames_processed']} frames",
                         f"Pose detected in {summary['pose_detection_percent']:.1f}% of frames", "", "JOINT ANGLES"]
                for key, stats in summary["joint_angle_summary_degrees"].items():
                    nice = key.replace("_angle_deg", "").replace("_", " ").title()
                    lines.append(f"{nice:<18} mean {stats['mean']:>6.1f}°    range {stats['min']:.1f}–{stats['max']:.1f}°")
                lines += ["", "Files saved:", f"  {Path(payload['summary']).parent / (Path(payload['summary']).stem.replace('_summary', '_annotated') + '.mp4')}",
                          f"  {Path(payload['summary']).parent / (Path(payload['summary']).stem.replace('_summary', '_frames') + '.csv')}",
                          f"  {summary.get('phase_chart_svg', '')}",
                          f"  {payload['summary']}"]
                self._set_result("\n".join(lines))
                self.phase_summary = summary.get("estimated_gait_phase_occupancy", {})
                self._redraw_phase_chart()
                self.status.configure(text="Complete")
                self.open_button.configure(state="normal")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _set_result(self, text: str) -> None:
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", text)
        self.result.configure(state="disabled")

    def _redraw_phase_chart(self) -> None:
        canvas = self.phase_chart
        canvas.delete("all")
        width = max(400, canvas.winfo_width())
        if not self.phase_summary:
            canvas.create_text(18, 30, anchor="w", text="Run an analysis to see estimated stance and swing occupancy.", fill="#66788a", font=("Segoe UI", 10))
            canvas.create_text(18, 62, anchor="w", text="Estimates use ankle height and should be checked against the source video.", fill="#66788a", font=("Segoe UI", 9))
            return
        stance_total = sum(self.phase_summary[s].get("stance_frames", 0) for s in self.phase_summary)
        swing_total = sum(self.phase_summary[s].get("swing_frames", 0) for s in self.phase_summary)
        top = "stance" if stance_total >= swing_total else "swing"
        canvas.create_text(18, 17, anchor="w", text=f"Most frequent estimate: {top.title()}  ·  {max(stance_total, swing_total)} tracked frames", fill="#183b56", font=("Segoe UI", 10, "bold"))
        left, right = 112, width - 24
        bar_width = max(100, right - left)
        for i, side in enumerate(("left", "right")):
            item = self.phase_summary.get(side)
            if not item:
                continue
            y = 43 + i * 34
            stance = float(item.get("stance_percent", 0))
            swing = float(item.get("swing_percent", 0))
            stance_w = bar_width * stance / 100
            canvas.create_text(18, y + 9, anchor="w", text=side.title(), fill="#34495e", font=("Segoe UI", 9, "bold"))
            canvas.create_rectangle(left, y, left + stance_w, y + 18, fill="#3182ce", outline="")
            canvas.create_rectangle(left + stance_w, y, left + bar_width, y + 18, fill="#ed9b40", outline="")
            canvas.create_text(left + 6, y + 9, anchor="w", text=f"Stance {stance:.1f}%", fill="white", font=("Segoe UI", 8, "bold"))
            if swing > 12:
                canvas.create_text(right - 6, y + 9, anchor="e", text=f"Swing {swing:.1f}%", fill="white", font=("Segoe UI", 8, "bold"))
        canvas.create_rectangle(18, 94, 28, 104, fill="#3182ce", outline="")
        canvas.create_text(34, 99, anchor="w", text="stance estimate", fill="#526579", font=("Segoe UI", 8))
        canvas.create_rectangle(130, 94, 140, 104, fill="#ed9b40", outline="")
        canvas.create_text(146, 99, anchor="w", text="swing estimate", fill="#526579", font=("Segoe UI", 8))

    def _open_output(self) -> None:
        path = Path(self.output.get())
        if path.exists():
            import os
            os.startfile(path)  # type: ignore[attr-defined]


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--run-analysis":
        import gait_cv
        sys.argv = ["gait_cv.py", *sys.argv[2:]]
        gait_cv.main()
        raise SystemExit(0)
    GaitApp().mainloop()
