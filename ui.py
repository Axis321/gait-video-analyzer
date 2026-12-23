"""Small Windows desktop interface for the OpenCV gait video pipeline."""
from __future__ import annotations

import json
import math
import webbrowser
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
        self.geometry("900x820")
        self.minsize(680, 600)
        self.configure(bg="#111e23")
        self.video = tk.StringVar()
        self.output = tk.StringVar(value=str(APP_DIR / "output"))
        self.scale = tk.StringVar()
        self.direction = tk.StringVar(value="auto")
        self.previous = tk.StringVar()
        self.force_csv = tk.StringVar()
        self.force_offset = tk.StringVar(value="0")
        self.report_path = None
        self.messages: queue.Queue[tuple[str, str]] = queue.Queue()
        self.running = False
        self._build()
        self.after(100, self._poll)

    def _build(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111e23")
        style.configure("TLabel", background="#111e23", foreground="#e4eff0", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"), foreground="#e4eff0")
        style.configure("Sub.TLabel", foreground="#9db6bd")
        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 8))
        style.configure("Run.TButton", background="#4bced0", foreground="#111e23", font=("Segoe UI", 10, "bold"))
        style.map("Run.TButton", background=[("active", "#7ce5e4"), ("disabled", "#30474f")])

        style.configure("TButton", background="#172a30", foreground="#e4eff0", bordercolor="#33494f", lightcolor="#33494f", darkcolor="#33494f")
        style.map("TButton", background=[("active", "#30474f")], foreground=[("disabled", "#78969e")])
        style.configure("TEntry", fieldbackground="#172a30", foreground="#e4eff0", insertcolor="#e4eff0", bordercolor="#33494f")
        style.configure("TCombobox", fieldbackground="#172a30", foreground="#e4eff0", background="#30474f", arrowcolor="#e4eff0")
        style.map("TCombobox", fieldbackground=[("readonly", "#172a30")], foreground=[("readonly", "#e4eff0")])
        self.option_add("*TCombobox*Listbox.background", "#172a30")
        self.option_add("*TCombobox*Listbox.foreground", "#e4eff0")
        style.configure("TLabelframe", background="#111e23", bordercolor="#33494f")
        style.configure("TLabelframe.Label", background="#111e23", foreground="#e4eff0")
        style.configure("TProgressbar", troughcolor="#172a30", background="#4bced0")
        style.configure("Vertical.TScrollbar", troughcolor="#111e23", background="#30474f", arrowcolor="#e4eff0")

        viewport = ttk.Frame(self)
        viewport.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(viewport, bg="#111e23", highlightthickness=0)
        scrollbar = ttk.Scrollbar(viewport, orient="vertical", command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=scrollbar.set)
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        main = ttk.Frame(self.scroll_canvas, padding=26)
        self._main_window = self.scroll_canvas.create_window((0, 0), window=main, anchor="nw")
        main.bind("<Configure>", lambda _event: self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind("<Configure>", lambda event: self.scroll_canvas.itemconfigure(self._main_window, width=event.width))
        self.bind_all("<MouseWheel>", lambda event: self.scroll_canvas.yview_scroll(-int(event.delta / 120), "units"))
        ttk.Label(main, text="Gait Video Analyzer", style="Title.TLabel").pack(anchor="w")
        ttk.Label(main, text="Upload a walking video. The seven-step analysis opens when processing finishes.", style="Sub.TLabel").pack(anchor="w", pady=(4, 22))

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

        options = ttk.LabelFrame(main, text="Optional measurement inputs", padding=12)
        options.pack(fill="x", pady=(10, 0))
        ttk.Label(options, text="Pixels per metre (known horizontal floor reference; leave blank if unknown)").pack(anchor="w")
        scale_row = ttk.Frame(options)
        scale_row.pack(fill="x", pady=(5, 8))
        ttk.Entry(scale_row, textvariable=self.scale, width=12).pack(side="left")
        ttk.Label(scale_row, text="Walking direction").pack(side="left", padx=(14, 6))
        ttk.Combobox(scale_row, textvariable=self.direction, values=("auto", "left", "right"), state="readonly", width=8).pack(side="left")
        for label, var, filetypes in (
            ("Previous visit summary (JSON)", self.previous, [("Summary", "*.json")]),
            ("Synchronized vertical force log (optional CSV)", self.force_csv, [("Force log", "*.csv")]),
        ):
            ttk.Label(options, text=label).pack(anchor="w")
            r = ttk.Frame(options)
            r.pack(fill="x", pady=(3, 6))
            ttk.Entry(r, textvariable=var).pack(side="left", fill="x", expand=True)
            ttk.Button(r, text="Browse…", command=lambda v=var, f=filetypes: self._pick_optional(v, f)).pack(side="left", padx=4)
        r = ttk.Frame(options)
        r.pack(fill="x")
        ttk.Label(r, text="Force time offset (seconds)").pack(side="left")
        ttk.Entry(r, textvariable=self.force_offset, width=9).pack(side="left", padx=8)

        actions = ttk.Frame(main)
        actions.pack(fill="x", pady=16)
        self.run_button = ttk.Button(actions, text="Analyze video", style="Run.TButton", command=self._run)
        self.run_button.pack(side="left")
        self.open_button = ttk.Button(actions, text="Open output folder", command=self._open_output, state="disabled")
        self.open_button.pack(side="left", padx=8)
        self.report_button = ttk.Button(actions, text="Open detailed report", command=self._open_report, state="disabled")
        self.report_button.pack(side="left", padx=(0, 8))
        self.progress = ttk.Progressbar(actions, mode="indeterminate", length=140)
        self.progress.pack(side="right", padx=(12, 0))
        self.status = ttk.Label(actions, text="Ready")
        self.status.pack(side="right")

        ttk.Label(main, text="RESULT", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 6))
        self.result = tk.Text(main, height=16, wrap="word", bg="#172a30", fg="#e4eff0", relief="solid", borderwidth=1,
                              font=("Consolas", 10), insertbackground="#e4eff0", padx=12, pady=10, state="disabled")
        self.result.pack(fill="both", expand=True)
        ttk.Label(main, text="ESTIMATED GAIT STAGE PERCENTAGES", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(12, 5))
        self.phase_chart = tk.Canvas(main, height=315, bg="#172a30", highlightthickness=1, highlightbackground="#33494f")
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

    def _pick_optional(self, variable, filetypes) -> None:
        path = filedialog.askopenfilename(filetypes=filetypes)
        if path:
            variable.set(path)

    def _open_report(self) -> None:
        if self.report_path and self.report_path.is_file():
            webbrowser.open(self.report_path.resolve().as_uri())

    def _pick_output(self) -> None:
        path = filedialog.askdirectory(title="Choose output folder")
        if path:
            self.output.set(path)

    def _run(self) -> None:
        video = Path(self.video.get())
        if not video.is_file():
            messagebox.showerror("Choose a video", "Select a valid video file first.")
            return
        args = ["--direction", self.direction.get()]
        try:
            if self.scale.get().strip():
                scale = float(self.scale.get())
                if not math.isfinite(scale) or scale <= 0:
                    raise ValueError("Scale must be positive and finite.")
                args += ["--pixels-per-metre", str(scale)]
            if self.previous.get().strip():
                previous = Path(self.previous.get())
                if not previous.is_file():
                    raise ValueError("Previous summary does not exist.")
                args += ["--previous", str(previous.resolve())]
            if self.force_csv.get().strip():
                force = Path(self.force_csv.get())
                if not force.is_file():
                    raise ValueError("Force CSV does not exist.")
                offset = float(self.force_offset.get())
                if not math.isfinite(offset):
                    raise ValueError("Force offset must be finite.")
                args += ["--force-csv", str(force.resolve()), "--force-offset", str(offset)]
        except ValueError as exc:
            messagebox.showerror("Check measurement inputs", str(exc))
            return
        video = video.resolve()
        out = Path(self.output.get()).resolve()
        self.report_path = None
        self.report_button.configure(state="disabled")
        self.running = True
        self.run_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.progress.start(12)
        self.status.configure(text="Analyzing…")
        self._set_result("Reading video and detecting pose landmarks…\n")
        self.phase_summary = {}
        self._redraw_phase_chart()
        threading.Thread(target=self._worker, args=(video, out, args), daemon=True).start()

    def _worker(self, video: Path, out: Path, args: list[str]) -> None:
        if getattr(sys, "frozen", False):
            model = RESOURCE_DIR / "models" / "pose_landmarker_lite.task"
            command = [sys.executable, "--run-analysis", str(video), "--out", str(out), "--model", str(model), "--no-display"]
        else:
            command = [sys.executable, str(ROOT / "gait_cv.py"), str(video), "--out", str(out), "--no-display"]
        try:
            proc = subprocess.run(command + args, cwd=APP_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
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
                stage_analysis = summary.get("gait_stage_analysis", {})
                if stage_analysis.get("classified_frames"):
                    top_stage = stage_analysis["dominant_stage"]
                    top_pct = stage_analysis["aggregate_percentages"][top_stage]
                    lines += ["", f"Most observed stage: {top_stage} ({top_pct:.1f}% of classified frames)",
                              f"Complete gait cycles: {stage_analysis['complete_cycles']} · fallback boundaries: {stage_analysis['fallback_boundaries']}"]
                else:
                    lines += ["", "Gait-stage percentages unavailable: no complete gait cycles detected."]
                extended = summary.get("extended_gait", {})
                if extended:
                    lines += ["", "NEW VIDEO METRICS"]
                    labels = {"walking_speed_m_s": "Speed (m/s)", "step_length_m": "Step length (m)", "stride_length_m": "Stride length (m)",
                              "cadence_steps_min": "Cadence (steps/min)", "stance_percent": "Stance (%)", "swing_time_s": "Swing / lift-to-placement (s)"}
                    for key, label in labels.items():
                        val = extended["overall"].get(key)
                        lines.append(f"{label}: {val:.2f}" if val is not None else f"{label}: unavailable")
                    lines += ["", "Open detailed report for bilateral curves, phase angles, 3D playback and visit comparison."]
                self.report_path = Path(summary["extended_report_html"]) if summary.get("extended_report_html") else None
                if self.report_path and self.report_path.is_file():
                    self.report_button.configure(state="normal")
                lines += ["", "Files saved:", f"  {Path(payload['summary']).parent / (Path(payload['summary']).stem.replace('_summary', '_annotated') + '.mp4')}",
                          f"  {Path(payload['summary']).parent / (Path(payload['summary']).stem.replace('_summary', '_frames') + '.csv')}",
                          f"  {summary.get('stage_chart_svg', '')}",
                          f"  {payload['summary']}"]
                self._set_result("\n".join(lines))
                self.phase_summary = summary.get("gait_stage_analysis", {})
                self._redraw_phase_chart()
                self.status.configure(text="Complete")
                self.open_button.configure(state="normal")
                self._open_report()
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
        if not self.phase_summary or not self.phase_summary.get("classified_frames"):
            canvas.create_text(18, 34, anchor="w", text="No complete gait cycles were detected.", fill="#e4eff0", font=("Segoe UI", 11, "bold"))
            canvas.create_text(18, 64, anchor="w", text="Use a stable side view with both feet visible for several consecutive strides.", fill="#9db6bd", font=("Segoe UI", 9))
            left, right = 142, max(242, width - 52)
            for i, stage in enumerate(self.phase_summary.get("stage_order", [])):
                y = 91 + i * 24
                canvas.create_text(18, y + 7, anchor="w", text=stage, fill="#9db6bd", font=("Segoe UI", 8))
                canvas.create_rectangle(left, y, right, y + 14, fill="#30474f", outline="")
                canvas.create_text(right + 8, y + 7, anchor="w", text="n/a", fill="#9db6bd", font=("Segoe UI", 8))
            return
        top = self.phase_summary.get("dominant_stage") or "Unavailable"
        canvas.create_text(18, 20, anchor="w", text=f"Most observed: {top}  ·  {self.phase_summary.get('complete_cycles', 0)} complete cycles", fill="#e4eff0", font=("Segoe UI", 11, "bold"))
        percentages = self.phase_summary.get("aggregate_percentages", {})
        left, right = 142, width - 52
        bar_width = max(100, right - left)
        for i, stage in enumerate(self.phase_summary.get("stage_order", [])):
            percent = float(percentages.get(stage, 0))
            y = 42 + i * 30
            dominant = stage == top
            color = "#fb9055" if dominant else "#4bced0"
            font = ("Segoe UI", 9, "bold" if dominant else "normal")
            canvas.create_text(18, y + 9, anchor="w", text=stage, fill="#c0d3d7", font=font)
            canvas.create_rectangle(left, y, left + bar_width, y + 18, fill="#30474f", outline="")
            canvas.create_rectangle(left, y, left + bar_width * percent / 100, y + 18, fill=color, outline="")
            canvas.create_text(right + 8, y + 9, anchor="w", text=f"{percent:.1f}%", fill="#c0d3d7", font=font)
        fallback_count = self.phase_summary.get("fallback_boundaries", 0)
        canvas.create_text(18, 294, anchor="w", text=f"Combined left/right classified frames · timing fallbacks used: {fallback_count}", fill="#9db6bd", font=("Segoe UI", 8))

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

