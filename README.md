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

On a Windows computer with 64-bit Python 3.15 installed, double-click `Build Gait Analyzer EXE.bat`. It installs PyInstaller into `.venv`, downloads the model if needed, and packages the UI, analysis code, dependencies, and model into `dist\GaitAnalysisClinician.exe`. The EXE does not need Python installed on the computer where it runs. Build on Windows to create a Windows EXE; PyInstaller is not a cross-compiler. The EXE writes results under an `output` folder next to the EXE by default. If Inno Setup is installed, the same script also builds `dist\installer\GaitVideoAnalyzerSetup-x64.exe` with shortcuts.

The prebuilt Windows x64 EXE is available on the [v0.3.0 release page](https://github.com/user2453/gait-video-analyzer/releases/tag/v0.3.0).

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
