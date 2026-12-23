"""Experimental video gait measurements and report data, separate from legacy outputs.

All kinematics are estimates. No inferred forces, muscle activation or diagnoses.
"""
from __future__ import annotations

import csv
import math
from statistics import mean
from pathlib import Path

SIDES = ("left", "right")
JOINTS = ("hip", "knee", "ankle")
PHASES = ("Initial contact", "Loading response", "Mid stance", "Terminal stance",
          "Pre-swing", "Initial swing", "Mid-swing", "Terminal swing")
EVENTS = ("Initial contact", "Foot flat", "Mid stance", "Heel off", "Toe off")
METRICS = {"walking_speed_m_s": "Walking speed (m/s)", "step_length_m": "Step length (m)",
           "stride_length_m": "Stride length (m)", "cadence_steps_min": "Cadence (steps/min)",
           "stance_percent": "Stance (%)", "swing_percent": "Swing (%)",
           "step_time_s": "Step time (s)", "stride_time_s": "Stride time (s)",
           "stance_time_s": "Stance time (s)", "swing_time_s": "Swing / lift-to-placement time (s)"}


def avg(values):
    values = [v for v in values if v is not None and math.isfinite(v)]
    return round(mean(values), 3) if values else None


def vector_angle(a, b):
    den = math.hypot(*a) * math.hypot(*b)
    if den <= 1e-9:
        return None
    return math.degrees(math.acos(max(-1., min(1., sum(x*y for x, y in zip(a, b))/den))))


def signed_angles(f, width, height, direction):
    """Side-view pixel angles; positive hip/knee flexion and ankle dorsiflexion."""
    result = dict.fromkeys(JOINTS)
    if f is None or direction is None:
        return result
    def p(j):
        if f.get(j + "_visibility", 0) < .5:
            return None
        xy = (f[j+"_x"] * width * direction, -f[j+"_y"] * height)
        return xy if all(math.isfinite(v) for v in xy) else None
    def diff(a, b):
        return (a[0] - b[0], a[1] - b[1]) if a is not None and b is not None else None
    h, k, a, heel, toe, shoulder = [p(j) for j in ("hip", "knee", "ankle", "heel", "toe", "shoulder")]
    thigh, trunk = diff(k, h), diff(h, shoulder)
    if thigh and trunk and math.hypot(*thigh) > 1e-9 and math.hypot(*trunk) > 1e-9:
        # Forward inclination of the thigh relative to the downward trunk axis.
        result["hip"] = (math.degrees(math.atan2(thigh[0], -thigh[1]) -
                                      math.atan2(trunk[0], -trunk[1])) + 180) % 360 - 180
    shank = diff(k, a)
    if thigh and shank:
        val = vector_angle(thigh, shank)
        if val is not None:
            result["knee"] = 180 - val
    foot = diff(toe, heel)
    if shank and foot:
        val = vector_angle(shank, foot)
        if val is not None:
            result["ankle"] = 90 - val
    return result


def infer_direction(tracks):
    vectors = [f["toe_x"]-f["heel_x"] for track in tracks.values() for f in track
               if f is not None and abs(f["toe_x"]-f["heel_x"]) > .005]
    if not vectors:
        return None
    positive = sum(v > 0 for v in vectors)/len(vectors)
    return 1 if positive >= .75 else -1 if positive <= .25 else None


def sample_curve(values, start, end, points=101):
    """Resample without interpolating across any missing pose samples."""
    output = []
    for i in range(points):
        t = start + (end-start)*i/(points-1)
        lo, hi = int(t), math.ceil(t)
        a, b = values[lo], values[hi]
        output.append(None if a is None or b is None else a+(b-a)*(t-lo))
    return output


def analyze(tracks, stage_analysis, fps, width, height, pixels_per_metre=None, direction=None):
    direction = direction or infer_direction(tracks)
    calibrated = bool(pixels_per_metre and direction)
    per_side, angles, events, all_contacts = {}, {}, [], []
    all_values = {key: [] for key in METRICS}
    curves, phase_angles, rom = {}, {}, {}
    for side in SIDES:
        track = tracks[side]
        data = stage_analysis["sides"][side]
        values = {joint: [] for joint in JOINTS}
        for f in track:
            for joint, value in signed_angles(f, width, height, direction).items():
                values[joint].append(value)
        angles[side] = values
        phase_angles[side] = {p: {j: [] for j in JOINTS} for p in PHASES}
        samples = {j: [] for j in JOINTS}
        metrics = {key: [] for key in METRICS}
        cycles = data.get("cycles", [])
        for i in data.get("contact_frames", []):
            all_contacts.append((i, side))
        floor = data.get("floor_y")
        for cycle in cycles:
            start, end, off = cycle["start"], cycle["end"], cycle["toe_off"]
            if not start < off < end or end >= len(track):
                continue
            # Do not report precise durations for cycles with large tracking gaps.
            if any(f is None for f in track[start:end+1]):
                continue
            duration = (end-start)/fps
            if duration <= 0:
                continue
            metrics["stride_time_s"].append(duration)
            metrics["stance_time_s"].append((off-start)/fps)
            metrics["swing_time_s"].append((end-off)/fps)
            metrics["stance_percent"].append(100*(off-start)/(end-start))
            metrics["swing_percent"].append(100*(end-off)/(end-start))
            heel_start, heel_end = track[start]["heel_x"], track[end]["heel_x"]
            if calibrated:
                distance = (heel_end-heel_start)*width*direction/pixels_per_metre
                if distance > 0:
                    metrics["stride_length_m"].append(distance)
                    metrics["walking_speed_m_s"].append(distance/duration)
            # Five visible foot events. Missing events remain absent rather than applying timing priors.
            foot_flat = next((i for i in range(start+1, off)
                              if floor is not None and min(track[i]["heel_y"], track[i]["toe_y"]) >= floor-.035), None)
            heel_off = None
            if foot_flat is not None:
                heel_off = next((i for i in range(foot_flat+1, off)
                                if track[i]["toe_y"] >= floor-.035 and track[i]["heel_y"] < floor-.05), None)
            mid = None
            if foot_flat is not None and heel_off is not None and heel_off > foot_flat+1:
                mid = min(range(foot_flat+1, heel_off), key=lambda i: abs(track[i]["ankle_x"]-track[i]["hip_x"]))
            for name, frame in zip(EVENTS, (start, foot_flat, mid, heel_off, off)):
                if frame is not None:
                    events.append({"side": side, "event": name, "frame": frame, "time_s": round(frame/fps, 3),
                                   "cycle_percent": round(100*(frame-start)/(end-start), 1)})
            for stage, first, last in cycle["intervals"]:
                for j in JOINTS:
                    phase_angles[side][stage][j].extend(values[j][first:last])
            for j in JOINTS:
                samples[j].append(sample_curve(values[j], start, end))
        curves[side] = {j: [avg([s[i] for s in samples[j]]) for i in range(101)] for j in JOINTS}
        rom[side] = {}
        for j, vals in values.items():
            valid = [v for v in vals if v is not None and math.isfinite(v)]
            rom[side][j] = {"min": round(min(valid), 1), "max": round(max(valid), 1),
                            "range": round(max(valid)-min(valid), 1), "valid_frames": len(valid)} if valid else None
        per_side[side] = metrics
        for phase in PHASES:
            phase_angles[side][phase] = {j: avg(v) for j, v in phase_angles[side][phase].items()}
    all_contacts.sort()
    # Only consecutive alternating contacts with visible heel landmarks are used.
    step_times = []
    for (i, s1), (j, s2) in zip(all_contacts, all_contacts[1:]):
        if s1 == s2 or j <= i or tracks[s1][i] is None or tracks[s2][j] is None:
            continue
        if any(f is None for f in tracks[s1][i:j+1]) or any(f is None for f in tracks[s2][i:j+1]):
            continue
        dt = (j-i)/fps
        if not .15 <= dt <= 3.0:
            continue
        step_times.append(dt)
        per_side[s2]["step_time_s"].append(dt)
        if calibrated:
            delta = (tracks[s2][j]["heel_x"]-tracks[s1][i]["heel_x"])*width*direction/pixels_per_metre
            if delta > 0:
                per_side[s2]["step_length_m"].append(delta)
    for side in SIDES:
        for key, vals in per_side[side].items():
            all_values[key].extend(vals)
    overall = {key: avg(vals) for key, vals in all_values.items()}
    overall["cadence_steps_min"] = round(60/mean(step_times), 2) if step_times else None
    by_side = {s: {k: avg(v) for k, v in per_side[s].items()} for s in SIDES}
    for s in SIDES:
        st = by_side[s]["stride_time_s"]
        by_side[s]["cadence_steps_min"] = round(120/st, 2) if st else None
    return {
        "schema_version": 1, "method": "Experimental single-camera side-view estimates",
        "calibration_pixels_per_metre": pixels_per_metre if calibrated else None,
        "direction": direction, "overall": overall, "by_side": by_side,
        "sample_counts": {k: len(v) for k, v in all_values.items()} | {"cadence_steps_min": len(step_times)},
        "angle_series": angles, "mean_cycle_angles": curves,
        "phase_angles": phase_angles, "range_of_motion": rom,
        "events": sorted(events, key=lambda e: (e["frame"], e["side"])),
        "phase_intervals": {s: [interval for cycle in stage_analysis["sides"][s].get("cycles", []) for interval in cycle["intervals"]] for s in SIDES},
        "contact_states": {s: stage_analysis["sides"][s].get("contact_states", []) for s in SIDES},
        "notes": ["Fixed, level side camera and straight overground walking are assumed; not suitable for turns, treadmill distance or moving camera.",
                  "Physical distances require a known scale in the walking plane; uncalibrated values are unavailable.",
                  "Contact and phase estimates use visual heuristics, and phase boundaries can include conventional fallback timing.",
                  "Muscle activation, ground reaction forces and pressure cannot be measured from ordinary video alone."],
    }


def read_force_csv(path, duration, offset=0.0):
    """Read already calibrated per-foot vertical force, shifted into video time."""
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            t, left, right = (float(row[k]) for k in ("time_s", "left_n", "right_n"))
            if not all(math.isfinite(x) for x in (t, left, right)) or min(left, right) < 0:
                raise ValueError("Force CSV must contain finite, nonnegative force values.")
            t += offset
            if 0 <= t <= duration:
                if rows and t <= rows[-1][0]:
                    raise ValueError("Force timestamps must increase.")
                rows.append([t, left, right])
    if len(rows) < 2:
        raise ValueError("No usable force samples overlap the video.")
    impulses = [sum((a[j]+b[j])*.5*(b[0]-a[0]) for a,b in zip(rows, rows[1:])) for j in (1,2)]
    total = sum(impulses)
    return {"source": "Imported calibrated vertical-force CSV; user-supplied alignment",
            "samples": rows, "load_share_percent": [round(100*x/total, 1) for x in impulses] if total else None,
            "coverage_s": [rows[0][0], rows[-1][0]], "offset_s": offset}
