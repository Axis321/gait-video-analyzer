# Third-party notices

This project bundles the MediaPipe Pose Landmarker Lite model in its Windows executable. The model is supplied by Google from the official MediaPipe model store and is licensed under Apache License 2.0. See the [model page](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker) and [Apache 2.0 license text](https://www.apache.org/licenses/LICENSE-2.0).

The executable also bundles MediaPipe, OpenCV, NumPy, and other Python packages listed in `requirements.txt`. Their respective license files and notices are distributed by the upstream packages; consult those projects for their current terms. PyInstaller is used at build time and is not bundled as a runtime package.

The gait-analysis source in this repository is licensed under MIT; see `LICENSE`.
