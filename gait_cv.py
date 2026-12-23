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
import gait_metrics
from gait_report import export_report
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

GAIT_STAGES = (
    "Initial contact", "Loading response", "Mid stance", "Terminal stance",
    "Pre-swing", "Initial swing", "Mid-swing", "Terminal swing",
)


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


def detect_contact_events(track: list[dict[str, float] | None]) -> tuple[list[int], list[int], float | None, list[bool | None]]:
    """Estimate initial-contact and toe-off events from foot height over a floor reference."""
    floor_samples = [max(f["heel_y"], f["toe_y"]) for f in track if f is not None]
    if not floor_samples:
        return [], [], None, [None] * len(track)
    floor_samples.sort()
    floor_y = floor_samples[min(len(floor_samples) - 1, int(0.95 * (len(floor_samples) - 1)))]
    raw: list[bool | None] = [
        (max(f["heel_y"], f["toe_y"]) >= floor_y - 0.035) if f is not None else None
        for f in track
    ]
    smooth: list[bool | None] = []
    for i, value in enumerate(raw):
        if value is None:
            smooth.append(None)
            continue
        sample = [v for v in raw[max(0, i - 2):min(len(raw), i + 3)] if v is not None]
        smooth.append(sum(bool(v) for v in sample) >= (len(sample) / 2))
    contacts: list[int] = []
    toeoffs: list[int] = []
    previous: bool | None = None
    for i, state in enumerate(smooth):
        if state is True and previous is False:
            contacts.append(i)
        elif state is False and previous is True:
            toeoffs.append(i)
        previous = state
    return contacts, toeoffs, floor_y, smooth


def _nearest_event(events: list[int], start: int, length: int, low: float, high: float, expected: float) -> int | None:
    lo = start + int(length * low)
    hi = start + int(length * high)
    choices = [event for event in events if lo <= event <= hi]
    target = start + int(length * expected)
    return min(choices, key=lambda event: abs(event - target)) if choices else None


def classify_gait_stages(
    tracks: dict[str, list[dict[str, float] | None]],
) -> dict[str, object]:
    """Estimate the eight gait-cycle stages from detected cycles and kinematic landmarks.

    When an event is not visible, the relevant boundary falls back to the conventional
    approximate timing for that event. The output records how many such fallbacks were used.
    """
    events = {side: detect_contact_events(track) for side, track in tracks.items()}
    per_side: dict[str, dict[str, object]] = {}
    aggregate_counts = {stage: 0 for stage in GAIT_STAGES}
    total_cycles = 0
    total_fallbacks = 0
    for side, track in tracks.items():
        opposite = "right" if side == "left" else "left"
        contacts, toeoffs, floor_y, contact_states = events[side]
        opposite_contacts, opposite_toeoffs, _, _ = events[opposite]
        counts = {stage: 0 for stage in GAIT_STAGES}
        complete_cycles = 0
        fallback_count = 0
        cycles = []
        for cycle_index in range(len(contacts) - 1):
            start, end = contacts[cycle_index], contacts[cycle_index + 1]
            length = end - start
            if length < 8:
                continue
            ipsi_to = next((event for event in toeoffs if start < event < end), None)
            # A full cycle must contain an estimated toe-off to avoid inventing a swing phase.
            if ipsi_to is None:
                continue
            def boundary(events_in: list[int], low: float, high: float, expected: float, previous: int) -> int:
                nonlocal fallback_count
                detected = _nearest_event(events_in, start, length, low, high, expected)
                if detected is None:
                    fallback_count += 1
                    detected = start + int(length * expected)
                return min(end - 1, max(previous + 1, detected))

            # Standard phase transitions, using video events where available and
            # conventional cycle timing only for hidden/unclear boundaries.
            initial_contact_end = min(end, start + 1)
            contra_to = boundary(opposite_toeoffs, 0.05, 0.24, 0.10, initial_contact_end)

            heel_off_events: list[int] = []
            if floor_y is not None:
                for i in range(start + 1, min(end, len(track))):
                    f = track[i]
                    if f is not None and f["toe_y"] >= floor_y - 0.035 and f["heel_y"] < floor_y - 0.05:
                        heel_off_events.append(i)
            heel_off = boundary(heel_off_events, 0.22, 0.47, 0.36, contra_to)
            contra_ic = boundary(opposite_contacts, 0.40, 0.60, 0.50, heel_off)
            if not contra_ic < ipsi_to < end - 2:
                continue  # Do not move a detected toe-off to fit a conventional timeline.

            flexion_candidates = [
                (i, track[i]["knee_angle"]) for i in range(ipsi_to, end)
                if track[i] is not None and math.isfinite(track[i]["knee_angle"])
            ]
            detected_flexion = min(flexion_candidates, key=lambda item: item[1])[0] if flexion_candidates else None
            swing_start = ipsi_to
            flexion_default = start + int(length * 0.73)
            if detected_flexion is not None and start + int(length * 0.62) <= detected_flexion <= start + int(length * 0.84):
                flexion_end = detected_flexion
            else:
                flexion_end = flexion_default
                fallback_count += 1
            flexion_end = min(end - 2, max(swing_start + 1, flexion_end))

            tibia_angles = [
                (i, math.degrees(math.atan2(abs(track[i]["ankle_x"] - track[i]["knee_x"]),
                                             max(1e-6, abs(track[i]["ankle_y"] - track[i]["knee_y"])))))
                for i in range(flexion_end, end) if track[i] is not None
            ]
            detected_vertical = min(tibia_angles, key=lambda item: item[1])[0] if tibia_angles else None
            vertical_default = start + int(length * 0.87)
            if detected_vertical is not None and start + int(length * 0.78) <= detected_vertical <= start + int(length * 0.96):
                vertical_end = detected_vertical
            else:
                vertical_end = vertical_default
                fallback_count += 1
            vertical_end = min(end - 1, max(flexion_end + 1, vertical_end))

            intervals = (
                (GAIT_STAGES[0], start, initial_contact_end),
                (GAIT_STAGES[1], initial_contact_end, contra_to),
                (GAIT_STAGES[2], contra_to, heel_off),
                (GAIT_STAGES[3], heel_off, contra_ic),
                (GAIT_STAGES[4], contra_ic, ipsi_to),
                (GAIT_STAGES[5], ipsi_to, flexion_end),
                (GAIT_STAGES[6], flexion_end, vertical_end),
                (GAIT_STAGES[7], vertical_end, end),
            )
            if any(a >= b for _, a, b in intervals):
                continue
            complete_cycles += 1
            cycles.append({"start": start, "end": end, "toe_off": ipsi_to, "intervals": intervals})
            for stage, first, last in intervals:
                counts[stage] += sum(1 for i in range(first, last) if track[i] is not None)

        classified = sum(counts.values())
        percentages = {stage: round(100 * counts[stage] / classified, 1) if classified else None for stage in GAIT_STAGES}
        side_dominant = max(GAIT_STAGES, key=lambda stage: counts[stage]) if classified else None
        per_side[side] = {
            "phase_frame_counts": counts,
            "phase_percentages": percentages,
            "dominant_stage": side_dominant,
            "complete_cycles": complete_cycles,
            "classified_frames": classified,
            "fallback_boundaries": fallback_count,
            "cycles": cycles, "contact_frames": contacts, "toe_off_frames": toeoffs,
            "contact_states": contact_states, "floor_y": floor_y,
        }
        for stage in GAIT_STAGES:
            aggregate_counts[stage] += counts[stage]
        total_cycles += complete_cycles
        total_fallbacks += fallback_count

    aggregate_total = sum(aggregate_counts.values())
    aggregate_percentages = {
        stage: round(100 * aggregate_counts[stage] / aggregate_total, 1) if aggregate_total else None
        for stage in GAIT_STAGES
    }
    dominant = max(GAIT_STAGES, key=lambda stage: aggregate_counts[stage]) if aggregate_total else None
    return {
        "stage_order": list(GAIT_STAGES),
        "aggregate_frame_counts": aggregate_counts,
        "aggregate_percentages": aggregate_percentages,
        "dominant_stage": dominant,
        "complete_cycles": total_cycles,
        "classified_frames": aggregate_total,
        "fallback_boundaries": total_fallbacks,
        "sides": per_side,
        "method": "Contact from low heel/toe height; heel-off, opposite-limb events, knee flexion and tibia alignment where visible; conventional timing fallback when an event is unavailable.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", help="Input video path, or camera index such as 0")
    parser.add_argument("--out", default="output", help="Output directory")
    parser.add_argument("--no-display", action="store_true", help="Do not open preview window")
    parser.add_argument("--model", default="models/pose_landmarker_lite.task", help="MediaPipe Pose Landmarker .task model")
    parser.add_argument("--pixels-per-metre", type=float, help="Measured horizontal pixels per metre in the walking plane (fixed side view)")
    parser.add_argument("--direction", choices=("auto", "left", "right"), default="auto")
    parser.add_argument("--previous", type=Path, help="Previous extended summary JSON from the same patient/protocol")
    parser.add_argument("--force-csv", type=Path, help="Optional calibrated per-foot force CSV: time_s,left_n,right_n")
    parser.add_argument("--force-offset", type=float, default=0., help="Seconds added to force log timestamps to align with video")
    args = parser.parse_args()
    if args.pixels_per_metre is not None and (not math.isfinite(args.pixels_per_metre) or args.pixels_per_metre <= 0):
        parser.error("--pixels-per-metre must be a positive finite number")
    if not math.isfinite(args.force_offset):
        parser.error("--force-offset must be finite")
    previous = json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None
    if previous is not None and (not isinstance(previous, dict) or previous.get("extended_gait", {}).get("schema_version") != 1):
        parser.error("Previous summary must be generated by the extended analyzer")
    source: str | int = int(args.video) if args.video.isdigit() else args.video
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(args.video).stem if not args.video.isdigit() else "webcam"

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise SystemExit(f"Could not open video source: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or fps <= 0:
        fps = 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video_out = cv2.VideoWriter(str(out / f"{stem}_annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    model_path = Path(args.model)
    if not model_path.is_file():
        raise SystemExit(f"Pose model not found: {model_path}. Run Start Gait Analyzer.bat to download it, or use --model.")
    # MediaPipe Tasks indices: hip, knee, ankle, heel, foot index.
    indices = {"left": (23, 25, 27, 29, 31), "right": (24, 26, 28, 30, 32)}
    connections = ((23, 25), (25, 27), (27, 29), (29, 31), (24, 26), (26, 28), (28, 30), (30, 32), (23, 24))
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
        fields += [f"{side}_{joint}_{axis}" for joint in ("hip", "knee", "ankle", "heel", "toe") for axis in ("x", "y", "visibility")]
        fields += [f"{side}_knee_angle_deg", f"{side}_hip_angle_deg"]

    angle_values: dict[str, list[float]] = {"left_knee_angle_deg": [], "right_knee_angle_deg": [],
                                           "left_hip_angle_deg": [], "right_hip_angle_deg": []}
    gait_tracks: dict[str, list[dict[str, float] | None]] = {"left": [], "right": []}
    world_frames = []
    image_frames = []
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
            world = result.pose_world_landmarks[0] if result.pose_world_landmarks else []
            world_frames.append([
                [round(p.x, 5), round(p.y, 5), round(p.z, 5)]
                if (p.visibility or 0) >= .5 and all(math.isfinite(v) for v in (p.x, p.y, p.z)) else None
                for p in world
            ] if world else None)
            image_pose = result.pose_landmarks[0] if result.pose_landmarks else []
            image_frames.append([
                [round(p.x, 5), round(p.y, 5)]
                if (p.visibility or 0) >= .5 and all(math.isfinite(v) for v in (p.x, p.y)) else None
                for p in image_pose
            ] if image_pose else None)
            row: dict[str, float | int] = {"frame": frame_i, "time_s": frame_i / fps}
            if result.pose_landmarks:
                detected_frames += 1
                pts = result.pose_landmarks[0]
                for start, end in connections:
                    p1, p2 = pts[start], pts[end]
                    a = (int(p1.x * width), int(p1.y * height))
                    b = (int(p2.x * width), int(p2.y * height))
                    color = (150, 160, 160) if (start, end) == (23, 24) else ((180, 160, 0) if start % 2 else (20, 130, 250))
                    cv2.line(frame, a, b, color, 3, cv2.LINE_AA)
                for side, ids in indices.items():
                    coords = []
                    shoulder = pts[11 if side == "left" else 12]
                    point_values: dict[str, float] = {"shoulder_x": shoulder.x, "shoulder_y": shoulder.y,
                                                     "shoulder_visibility": shoulder.visibility or 0.}
                    color = (180, 160, 0) if side == "left" else (20, 130, 250)
                    for joint, idx in zip(("hip", "knee", "ankle", "heel", "toe"), ids):
                        p = pts[idx]
                        coords.append((p.x, p.y))
                        visibility = p.visibility if p.visibility is not None else 0.0
                        row.update({f"{side}_{joint}_x": p.x, f"{side}_{joint}_y": p.y,
                                    f"{side}_{joint}_visibility": visibility})
                        point_values[f"{joint}_x"] = p.x
                        point_values[f"{joint}_y"] = p.y
                        point_values[f"{joint}_visibility"] = visibility
                        cv2.circle(frame, (int(p.x * width), int(p.y * height)), 5, color, -1, cv2.LINE_AA)
                    row[f"{side}_knee_angle_deg"] = angle(coords[0], coords[1], coords[2])
                    # Hip angle relative to a vertical trunk reference through the hip.
                    knee = coords[1]
                    row[f"{side}_hip_angle_deg"] = angle((coords[0][0], coords[0][1] - 1), coords[0], knee)
                    for metric in (f"{side}_knee_angle_deg", f"{side}_hip_angle_deg"):
                        value = float(row[metric])
                        if math.isfinite(value):
                            angle_values[metric].append(value)
                    point_values["knee_angle"] = angle(*[(x * width, y * height) for x, y in coords[:3]])
                    gait_tracks[side].append(
                        point_values if min(point_values["heel_visibility"], point_values["toe_visibility"], point_values["knee_visibility"]) >= 0.5 else None
                    )
            if not result.pose_landmarks:
                gait_tracks["left"].append(None)
                gait_tracks["right"].append(None)
            writer.writerow(row)
            video_out.write(frame)
            frame_i += 1
            if not args.no_display:
                cv2.imshow("Gait pose (press q to stop)", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    cap.release()
    video_out.release()
    cv2.destroyAllWindows()
    duration_s = frame_i / fps
    gait_stage_analysis = classify_gait_stages(gait_tracks)
    stage_chart_path = out / f"{stem}_gait_stages.svg"
    dominant_stage = gait_stage_analysis["dominant_stage"]
    chart_lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="410" viewBox="0 0 900 410">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="24" y="34" font-family="Arial,sans-serif" font-size="21" font-weight="700" fill="#183b56">Estimated gait-stage distribution</text>',
    ]
    if gait_stage_analysis["classified_frames"]:
        chart_lines.append(f'<text x="24" y="59" font-family="Arial,sans-serif" font-size="14" fill="#526579">Most observed: {dominant_stage}  |  {gait_stage_analysis["complete_cycles"]} complete cycles classified</text>')
        for i, stage in enumerate(GAIT_STAGES):
            y = 88 + i * 32
            percent = float(gait_stage_analysis["aggregate_percentages"][stage])
            color = "#e28a22" if stage == dominant_stage else "#4389c4"
            weight = 700 if stage == dominant_stage else 400
            chart_lines += [
                f'<text x="24" y="{y + 17}" font-family="Arial,sans-serif" font-size="14" font-weight="{weight}" fill="#34495e">{stage}</text>',
                f'<rect x="190" y="{y}" width="560" height="22" rx="4" fill="#edf1f5"/>',
                f'<rect x="190" y="{y}" width="{5.6 * percent:.1f}" height="22" rx="4" fill="{color}"/>',
                f'<text x="770" y="{y + 17}" font-family="Arial,sans-serif" font-size="14" font-weight="{weight}" fill="#34495e">{percent:.1f}%</text>',
            ]
        footer = "Percent of classified frames across both limbs. Some hidden events use conventional timing estimates; verify against video."
    else:
        chart_lines += [
            '<text x="24" y="105" font-family="Arial,sans-serif" font-size="16" fill="#526579">No complete gait cycles were detected.</text>',
            '<text x="24" y="134" font-family="Arial,sans-serif" font-size="13" fill="#526579">Use a stable side view with both feet visible for several consecutive strides.</text>',
        ]
        for i, stage in enumerate(GAIT_STAGES):
            y = 164 + i * 25
            chart_lines += [
                f'<text x="24" y="{y + 14}" font-family="Arial,sans-serif" font-size="12" fill="#66788a">{stage}</text>',
                f'<rect x="190" y="{y}" width="560" height="16" rx="4" fill="#edf1f5"/>',
                f'<text x="770" y="{y + 13}" font-family="Arial,sans-serif" font-size="12" fill="#66788a">n/a</text>',
            ]
        footer = "No stage percentages were generated because a complete cycle could not be supported by the video."
    chart_lines += [
        f'<text x="24" y="385" font-family="Arial,sans-serif" font-size="11" fill="#66788a">{footer}</text>',
        '</svg>',
    ]
    stage_chart_path.write_text("\n".join(chart_lines), encoding="utf-8")
    extended = gait_metrics.analyze(gait_tracks, gait_stage_analysis, fps, width, height,
                                    args.pixels_per_metre, {"left": -1, "right": 1}.get(args.direction))
    force = gait_metrics.read_force_csv(args.force_csv, duration_s, args.force_offset) if args.force_csv else None
    extended["force"] = {k: v for k, v in force.items() if k != "samples"} if force else None
    report_path = out / f"{stem}_report.html"
    world_path = out / f"{stem}_estimated_3d.json"
    world_path.write_text(json.dumps({"fps": fps, "method": "MediaPipe model-inferred hip-centred landmarks", "frames": world_frames}, allow_nan=False), encoding="utf-8")
    export_report(report_path, extended, fps, world_frames, previous, force,
                  image_frames=image_frames, image_size=[width, height],
                  source_video=None if args.video.isdigit() else args.video,
                  stage_analysis=gait_stage_analysis, annotated_video=out / f"{stem}_annotated.mp4")
    extended_csv = out / f"{stem}_bilateral_angles.csv"
    with extended_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "time_s"] + [f"{side}_{joint}_signed_deg" for side in gait_metrics.SIDES for joint in gait_metrics.JOINTS])
        for i in range(frame_i):
            writer.writerow([i, i/fps] + [extended["angle_series"][side][joint][i] for side in gait_metrics.SIDES for joint in gait_metrics.JOINTS])
    events_path = out / f"{stem}_foot_events.csv"
    with events_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["side", "event", "frame", "time_s", "cycle_percent"])
        writer.writeheader()
        writer.writerows(extended["events"])
    summary = {
        "extended_gait": extended,
        "extended_report_html": str(report_path.resolve()),
        "estimated_3d_json": str(world_path.resolve()),
        "bilateral_angles_csv": str(extended_csv.resolve()),
        "foot_events_csv": str(events_path.resolve()),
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
        "gait_stage_analysis": gait_stage_analysis,
        "stage_chart_svg": str(stage_chart_path),
        "notes": [
            "Angles are 2D image-plane estimates and depend on camera view, visibility, and landmark quality.",
            "The eight gait-stage labels are video-derived estimates with conventional timing fallbacks for hidden events; they are not validated clinical measurements.",
            "Verify stage boundaries against the video and clinical measurements before using this output in care.",
        ],
    }
    summary_path = out / f"{stem}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nVideo summary: {duration_s:.1f} s, {frame_i} frames, pose found in {summary['pose_detection_percent']:.1f}% of frames")
    for key, stats in summary["joint_angle_summary_degrees"].items():
        print(f"  {key}: mean {stats['mean']:.1f}°, range {stats['min']:.1f}–{stats['max']:.1f}°")
    if gait_stage_analysis["classified_frames"]:
        print(f"Most observed gait stage: {dominant_stage}")
        for stage, percent in gait_stage_analysis["aggregate_percentages"].items():
            print(f"  {stage}: {percent:.1f}%")
    else:
        print("Gait-stage percentages unavailable: no complete gait cycles detected.")
    print(f"\nSaved annotated video: {out / f'{stem}_annotated.mp4'}")
    print(f"Saved frame data:      {out / f'{stem}_frames.csv'}")
    print(f"Saved summary:         {summary_path}")
    print(f"Saved gait-stage graph:{stage_chart_path}")
    print(f"Saved detailed report: {report_path}")


if __name__ == "__main__":
    main()

