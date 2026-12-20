"""OpenCV + MediaPipe starter pipeline for video based gait measurements.

Exports pose landmarks and frame-level knee/hip angles. These measurements are
for research/education and are not a clinical diagnosis.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import json
import math
import os
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision


def prepare_mediapipe_windows_runtime() -> None:
    """Work around MediaPipe 0.10.30's missing Windows `free` DLL export."""
    if os.name != "nt":
        return
    from importlib import resources
    from mediapipe.tasks.python.core import mediapipe_c_bindings

    # Preload the library so its ctypes wrapper sees an attached free() function.
    # The Windows MediaPipe 0.10.30 wheel calls libmediapipe.free, though free is
    # exported by the Universal CRT instead. Keep the CRT object alive as well.
    if mediapipe_c_bindings._shared_lib is None:
        library_path = resources.files("mediapipe.tasks.c") / "libmediapipe.dll"
        shared_lib = ctypes.CDLL(str(library_path))
        try:
            shared_lib.free
        except AttributeError:
            runtime = ctypes.CDLL("ucrtbase.dll")
            runtime.free.argtypes = [ctypes.c_void_p]
            runtime.free.restype = None
            shared_lib.free = runtime.free
            mediapipe_c_bindings._ucrt_runtime = runtime
        mediapipe_c_bindings._shared_lib = shared_lib


def angle(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    """Return the angle ABC in degrees, or NaN when coordinates are degenerate."""
    ba = (a[0] - b[0], a[1] - b[1])
    bc = (c[0] - b[0], c[1] - b[1])
    den = math.hypot(*ba) * math.hypot(*bc)
    if den == 0:
        return float("nan")
    cos_value = max(-1.0, min(1.0, (ba[0] * bc[0] + ba[1] * bc[1]) / den))
    return math.degrees(math.acos(cos_value))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", help="Input video path, or camera index such as 0")
    parser.add_argument("--out", default="output", help="Output directory")
    parser.add_argument("--no-display", action="store_true", help="Do not open preview window")
    parser.add_argument("--model", default="models/pose_landmarker_lite.task", help="MediaPipe Pose Landmarker .task model")
    args = parser.parse_args()
    source: str | int = int(args.video) if args.video.isdigit() else args.video
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(args.video).stem if not args.video.isdigit() else "webcam"

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise SystemExit(f"Could not open video source: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video_out = cv2.VideoWriter(str(out / f"{stem}_annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    model_path = Path(args.model)
    if not model_path.is_file():
        raise SystemExit(f"Pose model not found: {model_path}. Run Start Gait Analyzer.bat to download it, or use --model.")
    # MediaPipe Tasks uses 33 landmarks: hips 23/24, knees 25/26, ankles 27/28.
    indices = {"left": (23, 25, 27), "right": (24, 26, 28)}
    connections = ((23, 25), (25, 27), (24, 26), (26, 28), (23, 24))
    options = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path.resolve())),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    fields = ["frame", "time_s"]
    for side in ("left", "right"):
        fields += [f"{side}_{joint}_{axis}" for joint in ("hip", "knee", "ankle") for axis in ("x", "y", "visibility")]
        fields += [f"{side}_knee_angle_deg", f"{side}_hip_angle_deg"]

    angle_values: dict[str, list[float]] = {"left_knee_angle_deg": [], "right_knee_angle_deg": [],
                                           "left_hip_angle_deg": [], "right_hip_angle_deg": []}
    ankle_tracks: dict[str, list[float | None]] = {"left": [], "right": []}
    detected_frames = 0
    frame_i = 0
    prepare_mediapipe_windows_runtime()
    with (out / f"{stem}_frames.csv").open("w", newline="", encoding="utf-8") as csv_file, \
            vision.PoseLandmarker.create_from_options(options) as pose:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = pose.detect_for_video(mp_image, int(frame_i * 1000 / fps))
            row: dict[str, float | int] = {"frame": frame_i, "time_s": frame_i / fps}
            if result.pose_landmarks:
                detected_frames += 1
                pts = result.pose_landmarks[0]
                for start, end in connections:
                    p1, p2 = pts[start], pts[end]
                    a = (int(p1.x * width), int(p1.y * height))
                    b = (int(p2.x * width), int(p2.y * height))
                    cv2.line(frame, a, b, (70, 220, 120), 3, cv2.LINE_AA)
                for side, ids in indices.items():
                    coords = []
                    for joint, idx in zip(("hip", "knee", "ankle"), ids):
                        p = pts[idx]
                        coords.append((p.x, p.y))
                        row.update({f"{side}_{joint}_x": p.x, f"{side}_{joint}_y": p.y,
                                    f"{side}_{joint}_visibility": p.visibility if p.visibility is not None else 0.0})
                        cv2.circle(frame, (int(p.x * width), int(p.y * height)), 5, (30, 90, 240), -1, cv2.LINE_AA)
                    ankle_tracks[side].append(coords[2][1])
                    row[f"{side}_knee_angle_deg"] = angle(coords[0], coords[1], coords[2])
                    # Hip angle relative to a vertical trunk reference through the hip.
                    knee = coords[1]
                    row[f"{side}_hip_angle_deg"] = angle((coords[0][0], coords[0][1] - 1), coords[0], knee)
                    for metric in (f"{side}_knee_angle_deg", f"{side}_hip_angle_deg"):
                        value = float(row[metric])
                        if math.isfinite(value):
                            angle_values[metric].append(value)
            if not result.pose_landmarks:
                ankle_tracks["left"].append(None)
                ankle_tracks["right"].append(None)
            writer.writerow(row)
            video_out.write(frame)
            if not args.no_display:
                cv2.imshow("Gait pose (press q to stop)", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            frame_i += 1
    cap.release()
    video_out.release()
    cv2.destroyAllWindows()
    duration_s = frame_i / fps
    phase_occupancy: dict[str, dict[str, float | int]] = {}
    totals = {"stance": 0, "swing": 0}
    for side, track in ankle_tracks.items():
        valid = sorted(v for v in track if v is not None)
        if not valid:
            continue
        # Estimate a floor reference from the lowest 5% of observed ankle points.
        floor_y = valid[min(len(valid) - 1, int(0.95 * (len(valid) - 1)))]
        stance = sum(1 for y in track if y is not None and y >= floor_y - 0.045)
        swing = sum(1 for y in track if y is not None) - stance
        count = stance + swing
        phase_occupancy[side] = {
            "stance_frames": stance,
            "swing_frames": swing,
            "stance_percent": round(100 * stance / count, 1) if count else 0,
            "swing_percent": round(100 * swing / count, 1) if count else 0,
            "valid_frames": count,
            "floor_reference_y_normalized": round(floor_y, 4),
        }
        totals["stance"] += stance
        totals["swing"] += swing
    dominant_phase = max(totals, key=totals.get) if sum(totals.values()) else None
    phase_chart_path = out / f"{stem}_phase_occupancy.svg"
    chart_lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="720" height="235" viewBox="0 0 720 235">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="24" y="32" font-family="Arial,sans-serif" font-size="19" font-weight="700" fill="#183b56">Estimated gait phase occupancy</text>',
        f'<text x="24" y="55" font-family="Arial,sans-serif" font-size="13" fill="#526579">Most frequent estimate: {dominant_phase.title() if dominant_phase else "unavailable"}</text>',
    ]
    for row_index, side in enumerate(("left", "right")):
        y = 88 + row_index * 54
        item = phase_occupancy.get(side)
        if item:
            stance_pct = float(item["stance_percent"])
            swing_pct = float(item["swing_percent"])
            chart_lines += [
                f'<text x="24" y="{y + 19}" font-family="Arial,sans-serif" font-size="14" font-weight="700" fill="#34495e">{side.title()}</text>',
                f'<rect x="112" y="{y}" width="{4.96 * stance_pct:.1f}" height="28" rx="4" fill="#3182ce"/>',
                f'<rect x="{112 + 4.96 * stance_pct:.1f}" y="{y}" width="{4.96 * swing_pct:.1f}" height="28" rx="4" fill="#ed9b40"/>',
                f'<text x="120" y="{y + 19}" font-family="Arial,sans-serif" font-size="12" font-weight="700" fill="white">Stance {stance_pct:.1f}%</text>',
                f'<text x="{600}" y="{y + 19}" text-anchor="end" font-family="Arial,sans-serif" font-size="12" font-weight="700" fill="white">Swing {swing_pct:.1f}%</text>',
            ]
        else:
            chart_lines.append(f'<text x="24" y="{y + 19}" font-family="Arial,sans-serif" font-size="14" fill="#66788a">{side.title()}: unavailable</text>')
    chart_lines += [
        '<text x="24" y="214" font-family="Arial,sans-serif" font-size="11" fill="#66788a">Approximate ankle-height estimate. Verify against source video; not a clinical gait-event measurement.</text>',
        '</svg>',
    ]
    phase_chart_path.write_text("\n".join(chart_lines), encoding="utf-8")
    summary = {
        "input_video": str(args.video),
        "duration_seconds": round(duration_s, 3),
        "fps": round(fps, 3),
        "frames_processed": frame_i,
        "pose_detected_frames": detected_frames,
        "pose_detection_percent": round(100 * detected_frames / frame_i, 1) if frame_i else 0,
        "joint_angle_summary_degrees": {
            key: {"mean": round(sum(vals) / len(vals), 1), "min": round(min(vals), 1), "max": round(max(vals), 1), "valid_frames": len(vals)}
            for key, vals in angle_values.items() if vals
        },
        "estimated_gait_phase_occupancy": phase_occupancy,
        "most_frequent_estimated_phase": dominant_phase,
        "phase_chart_svg": str(phase_chart_path),
        "notes": [
            "Angles are 2D image-plane estimates and depend on camera view, visibility, and landmark quality.",
            "Stance/swing occupancy is a rough ankle-height heuristic, not validated foot-contact or clinical gait-event detection; verify against the video.",
            "This output is for research/education and is not a clinical assessment.",
        ],
    }
    summary_path = out / f"{stem}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nVideo summary: {duration_s:.1f} s, {frame_i} frames, pose found in {summary['pose_detection_percent']:.1f}% of frames")
    for key, stats in summary["joint_angle_summary_degrees"].items():
        print(f"  {key}: mean {stats['mean']:.1f}°, range {stats['min']:.1f}–{stats['max']:.1f}°")
    print(f"\nSaved annotated video: {out / f'{stem}_annotated.mp4'}")
    print(f"Saved frame data:      {out / f'{stem}_frames.csv'}")
    print(f"Saved summary:         {summary_path}")


if __name__ == "__main__":
    main()
