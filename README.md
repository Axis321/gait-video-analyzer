# Gait Video Analyzer

This project uses OpenCV to read and annotate video and the MediaPipe Tasks Pose Landmarker to track body landmarks. It exports normalized hip, knee, and ankle coordinates plus frame-level knee and hip angles to CSV. It also includes a small example of training a sequence classifier from manually labeled videos.

For Windows with MediaPipe 0.10.30, the app applies a runtime compatibility fix for the package's missing `free` export before starting pose detection.

The output is an educational/research feature pipeline. The gait-stage graph estimates initial contact, loading response, mid stance, terminal stance, pre-swing, initial swing, mid-swing, and terminal swing. It estimates contact and toe-off from heel/toe height, uses visible kinematic events when possible, and falls back to conventional cycle timing for hidden events. The most frequent stage is highlighted and each stage gets a percentage of classified frames. These estimates have not been validated for clinical decisions; review the source video and compare with clinical measurements before use in care. A classifier trained from a small or non-representative set is not a validated clinical tool.

## Supported computers

The bundled application targets Windows 10/11 on x64 (Intel or AMD) laptops. The standalone EXE contains its Python runtime, so Python does not need to be installed on the laptop that runs it. This build does not target macOS, Linux, Windows ARM, or every possible driver/security configuration.

## Setup

Use 64-bit Python 3.15. The current code uses MediaPipe Tasks, which requires the downloaded Pose Landmarker model file.

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On Windows, double-click `Start Gait Analyzer.bat` instead. On first launch it creates `.venv`, installs the packages, downloads Google's Lite Pose Landmarker model, and opens the desktop app. Python 3.15 and an internet connection are needed for first-time setup. If `.venv` already exists from another Python version, delete that folder before launching so the batch file can recreate it with 3.15.

## Build a standalone EXE

On a Windows computer with 64-bit Python 3.15 installed, double-click `Build Gait Analyzer EXE.bat`. It installs PyInstaller into `.venv`, downloads the model if needed, and packages the UI, analysis code, dependencies, and model into `dist\GaitAnalyzer_Updated.exe`. The EXE does not need Python installed on the computer where it runs. Build on Windows to create a Windows EXE; PyInstaller is not a cross-compiler. The EXE writes results under an `output` folder next to the EXE by default. If Inno Setup is installed, the same script also builds `dist\installer\GaitVideoAnalyzerSetup-x64.exe` with shortcuts.

The prebuilt Windows x64 EXE is available on the [v0.3.1 release page](https://github.com/user2453/gait-video-analyzer/releases/tag/v0.3.1).

In the app, choose a video, choose an output folder if desired, and click **Analyze video**. Results and saved file paths appear in the result panel. Use **Open output folder** to view the generated files.

## Analyze a video

Put a side-view walking clip in `data` (or supply any path):

```powershell
python gait_cv.py data\walk_001.mp4 --out output\features
```

The command writes an annotated MP4, frame-by-frame CSV, JSON summary, and SVG graph with all eight estimated gait stages. The graph marks the most frequent stage and reports the percentage of classified frames in each stage. No percentages are produced when the video does not contain a complete detected gait cycle. Press `q` to stop preview. To process without a window:

```powershell
python gait_cv.py data\walk_001.mp4 --out output\features --no-display
```

For a webcam, use `python gait_cv.py 0`. Use a stable camera perpendicular to the walking direction and keep the whole body visible. Angles are 2D image-plane estimates, so camera placement and occlusion affect them.

## Training example

The included `labels.example.csv` shows the required format. Copy it to `labels.csv`, add one row per video, and use a consistent `subject_id` for every recording of the same person. Labels should represent the categories you intend to study, and videos should be split by person to avoid placing the same person's recordings in both train and evaluation sets.

Run analysis once per labeled video, then:

```powershell
python train_example.py labels.csv --feature-dir output\features --model output\gait_demo.joblib
```

The script reports a subject-held-out evaluation and saves a demo model. With very few subjects, the evaluation is unstable; gather more varied, consented recordings before drawing conclusions. `labels.example.csv` is only a format example, not training data.

## Related public projects and data

- [igait-niu/igait-mediapipe](https://github.com/igait-niu/igait-mediapipe) shows a MediaPipe/OpenCV pose extraction pipeline and skeleton-only output.
- [nihalanas/gait-analysis](https://github.com/nihalanas/gait-analysis) demonstrates joint-angle estimation and CSV export.
- [AbnerHqC/GaitSet](https://github.com/AbnerHqC/GaitSet) is a research gait-recognition model whose input is silhouette sequences. It is a separate deep-learning route; this starter exports pose features and does not directly run GaitSet.
- [CASIA Gait Database](http://www.cbsr.ia.ac.cn/english/Gait%20Databases.asp) is a commonly used research dataset. Access and usage restrictions apply; use data only under the dataset's terms and applicable consent/privacy rules.

The links above are reference implementations and dataset information, not cloned dependencies. The repository contains no patient video or dataset files.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for bundled software and model licensing references.


## Extended single-video gait report (experimental)

Existing annotated video, original frame CSV, summary JSON and gait-stage SVG
remain available. The desktop app additionally provides **Open detailed report**,
which opens a self-contained HTML report locally in a browser. New outputs:

- Bilateral hip/knee/ankle signed side-view estimates, video time traces,
  average 0–100% gait-cycle curves, phase means and illustrative reference values.
- Five visually estimated events (initial contact, foot flat, mid stance,
  heel off and toe off) and the original eight-phase classification. Unobserved
  events are omitted; phase boundaries may still use conventional timing.
- Step and stride timing, walking speed, lengths, cadence, stance and swing
  durations, joint range of motion and side-to-side ROM gaps.
- Rotatable, hip-centred, model-inferred 3D skeleton playback and exported
  `*_estimated_3d.json`. This is not calibrated multi-view triangulation.
- Previous visit comparison from another extended summary JSON.
- Optional calibrated vertical force CSV and total left/right loading share.
  No synthetic force, pressure, muscle activation or Parkinson's stage is generated.

### Recording and inputs

Record a straight overground walk with a fixed, level side-view camera, both
feet and shoulders visible, no zoom, turns or cuts. Multiple full strides
are needed. Select walking direction explicitly when automatic detection is
uncertain. For physical lengths and speed, measure the apparent pixel length
of a known horizontal reference in the same walking plane (for example a 2 m
reference appearing 400 px wide gives 200 px/m), then enter that scale.
It is an approximation; perspective and depth variation degrade accuracy.
Do not use this scale for treadmill measurements. Without scale, physical
distances/speed are unavailable; timing and angles may still be reported.

Select the prior session's `*_summary.json` to compare the same patient recorded
under the same protocol; no automatic clinical interpretation is made.
Optionally select a calibrated sensor CSV whose columns are
`time_s,left_n,right_n`, with strictly increasing seconds and nonnegative
vertical forces in newtons. Apply a known offset (seconds added to the sensor
timestamps to align to video); the software does not automatically synchronize
sensors. Imported force curves are separate from visually detected foot events.
The integrated load share is not a regional pressure map.

CLI example:

```bash
python gait_cv.py walk.mp4 --out output/walk --no-display --direction right --pixels-per-metre 200 --previous previous_summary.json
```

Optional CLI arguments: `--force-csv force.csv --force-offset 0.15`.
Additional files: `*_report.html`, `*_estimated_3d.json`,
`*_bilateral_angles.csv`, `*_foot_events.csv`.

Run pure-Python synthetic measurement/report tests with
`python -m unittest discover -s tests -v`. These tests do not establish accuracy
on patient video. For real-world clinical use, validate against reference
motion capture and force measurements with professional supervision.
No patient videos, sensor files or reports should be committed to the public repo.

Technical reference: [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker).

### Seven-step analysis viewer

The desktop window now uses the dark analysis theme and automatically opens
the local report after a successful run. The report follows the project mockup:
Videos arrive → Sync → Find joints → Build 3D → Joint angles → Foot events →
Report. Navigate with the tabs or Back / Next step, use Play all for the
guided tour, and play or scrub the recording independently. Drag the 3D
skeleton or use its rotation slider. The report includes source-video and
annotated-video links, with a local preview file chooser if the browser cannot
open the original. Only the single supplied camera is shown; other slots
are explicitly empty. Sensor alignment is manual; true multicamera
reconstruction, automatic sync, LiDAR and regional pressure remain pending.
The report is generated from actual analysis output, not simulated curves.

## Considerations / deferred research

This section records open design questions for later review. These items are not finalized requirements, committed hardware choices or implemented clinical features.

### Muscle activation and joint forces (deferred)

- [ ] Investigate OpenSim integration using calibrated 3D motion data, a subject-scaled musculoskeletal model and measured or appropriately modeled external loads.
- [ ] Evaluate six-axis force plates for measuring three force and three moment components. The proposed vertical load-cell checkerboard and thin-film pressure matrix do not directly measure horizontal ground reaction forces or free moments. Missing components must not be silently replaced with zeros or presented as measured data.
- [ ] Evaluate surface EMG as an optional, synchronized reference for electrical activation of accessible muscles. EMG does not directly measure muscle force, and not all muscles are accessible via surface electrodes.
- [ ] Assess inverse dynamics for net joint moments and muscle-force/activation estimation via static optimization or other validated modeling methods. Distinguish estimated joint loads, muscle forces and model activation from direct measurements.
- [ ] Consider a 3D muscle visualization and phase-specific activation comparison only after validating the estimates. Do not infer that a muscle is inactive, weak or needs a specific treatment solely from video or pressure data.
- [ ] Define synchronization, calibration, data-quality checks, uncertainty reporting and reference-equipment validation with biomechanics/clinical professionals before any patient-facing use.

**Status:** Deferred for later discussion. OpenSim, six-axis force plates, EMG, muscle activation visualization and comprehensive joint-force estimation are not confirmed additions to the current build. Retain the existing gait analysis workflow without fabricated muscle or joint-force outputs.

Reference: [OpenSim — Static Optimization](https://opensimconfluence.atlassian.net/wiki/spaces/OpenSim/pages/53085189/Working%2Bwith%2BStatic%2BOptimization).
