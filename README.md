# GaitLab — multimodal gait research workstation

Clean replacement for the original single-video analyzer, built as a local browser-based Python dashboard. The older application remains in its original Git branches.

## Launch
Use Python 3.11 or 3.12 (64-bit), preferably on a development PC first.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local address printed by Streamlit. The configured server listens on localhost only. For extraction, provide a compatible official MediaPipe Pose Landmarker .task model (download via the [MediaPipe model documentation](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker)); the file is not bundled. CSV-only calculation does not need the model.

## Workflow
1. Upload recordings/pose coordinates, camera calibration, vertical load-cell CSV, pressure mat CSV, LiDAR ankle tracks and optional prior session.
2. Review clock offsets, units, calibration and analysis settings.
3. Analyze and review overview, force/pressure results, motion capture, joint angles, events and comparison.
4. Export tables and session JSON for further research.

See [METHODS.md](METHODS.md) for exact CSV schemas, eight-phase event logic, formulae, limitations and deferred decisions.

## Proposed hardware
Four synchronized RGB cameras, stationary ankle-height 2D LiDAR, load-cell checkerboard plus thin-film pressure mapping, Raspberry Pi 5 and TV, ESP32-P4 result display. Independent acquisition/processing firmware, hardware streaming and onboard performance are not yet implemented/tested. Four-corner plate is an alternate vertical-force design, not required. Six-axis force plates and EMG remain considerations.

## Tests
```bash
python -m unittest discover -s tests -v
```

The tests use synthetic geometry and force signals; they are not patient validation. The original application is intentionally not part of this replacement branch. No clinical stage or treatment recommendation is inferred. Store consented data locally; do not commit recordings, sensor data or reports. Research only until professionally validated.
