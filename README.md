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

## Sensor fusion and cross-validation

The standalone `fusion.py` module is invoked during every **Analyze session** run. It keeps the individual sources visible, checks independent estimates against one another, selects or combines compatible observations and provides a traceable audit in **7 · Sensor verification**. It does not certify clinical accuracy. The module uses already calibrated, time-stamped, foot-labelled data, not raw hardware output.

### 1. Common time and geometry

- All time values are in seconds. Each uploaded stream has a separately configurable clock offset (added to its original timestamps); camera calibration includes per-camera offsets. No automatic clock synchronisation, clock drift estimation, time warping or hardware triggering is implemented.
- All measurements must refer to the same floor-aligned metric frame: x forward, y left, z upward. Fix the camera and LiDAR extrinsics upstream. Camera anatomical ankle landmarks and LiDAR observed leg centroids can differ physically: transform/calibrate them to an equivalent target before quantitative fusion.
- Compare matching foot labels and nearest timestamps within a configurable tolerance (35 ms initial default). Missing matches remain unverified; no zero substitution or extrapolation. For ankle observations the LiDAR samples form the reference timeline, with camera samples added when there is no nearby LiDAR observation. Nearest matches can reuse a camera sample; the number of matched rows is not a count of independent observations.
- A 2D side view supports comparison of forward x only, not lateral camera geometry. For calibrated multi-view pose, horizontal x/y can both be compared. z and anatomical joint-angle calculations always come from the original pose data.

### 2. Cross-validation (independent comparison, not fusion)

| Check | Primary and secondary data | Formula and action |
|---|---|---|
| Initial contact / toe-off | Load-cell, pressure-derived force, camera heel/toe height | Detect events independently in each stream. Compare like foot and event type. Signed timing difference Δt = t_secondary − t_primary. |
| Vertical force | Load-cell checkerboard / bilateral force vs pressure-derived force | F_load = Σ F_i; F_pressure = Σ (1000 × pressure_kPa × area_m²). Difference ΔF = F_load − F_pressure. |
| Centre of pressure (CoP) | Load-cell grid vs pressure mat, when both have loaded finite CoP | CoP = Σ (F_i × position_i) / Σ F_i; difference is Euclidean horizontal separation. Undefined during unloading or if a source has no position data. |
| Horizontal ankle position | Calibrated camera ankle vs processed LiDAR ankle track | 3D-camera mode: d = sqrt((x_L−x_C)²+(y_L−y_C)²); planar mode: d = abs(x_L−x_C). |

Contact candidate detection uses the same hysteretic force thresholds independently for load-cell and pressure-derived force, and the configured height threshold for a weaker camera proxy. Each foot/event type is matched separately between every available source pair: select smallest absolute time differences first, never reuse a candidate within that pair, and do not match outside the pairing window. A candidate without a match is explicitly labelled unmatched; it may reflect coverage, timing or a missed event and is not automatically a false detection. The pairing window must be selected for the gait protocol so adjacent cycles are not accidentally paired.

Force and CoP checks use load-cell timestamps with nearest pressure frames per foot; unmatched pressure-only times are not counted as independent checks. They are the same physical load measured two ways: **never add the readings**. Vertical force for downstream calculations remains the load-cell measurement where supplied, otherwise pressure-derived force. CoP and regional pressure results are retained separately.

Default **experimental** thresholds are 30 N force difference, 50 mm CoP difference, 80 mm horizontal ankle difference, 50 ms event difference, 150 ms event pairing window, and 35 ms sample matching tolerance. All are editable in the sidebar. These are not validated clinical thresholds and are not fitted to any particular scanner. Reference equipment and calibration trials must establish appropriate thresholds; errors, latency, frame rates, occlusion, body segment geometry and contact assignment affect these checks.

### 3. Sensor fusion and source prioritisation

The system distinguishes three operations:

1. **Measurement selection:** use the primary instrument for the measurement it directly measures. Contact events use load-cell force, then pressure-derived force if load data is absent, then camera height proxy if force is absent. Heel rise uses regional pressure before camera height. The vertical tibia event uses the camera. The selected IC/TO events carry their source and an agreement, disagreement, incomplete or not-cross-checked flag; conflicting force timestamps are not silently averaged or discarded. They remain primary measurements requiring review.
2. **Multimodal timing integration:** use contact events, regional heel unloading, selected horizontal ankle tracks and sagittal tibia angle together to construct the eight ordered gait phases. The algorithm refuses to invent missing phase boundaries; incomplete phases are reported as unavailable. Step/stride heel lengths, step width and speed retain camera geometry; selected ankle displacement is a separate quantity, not a heel-length substitute.
3. **Optional quantitative horizontal ankle fusion:** enabled only when the operator has calibrated comparable landmarks and independent, approximately unbiased measurement uncertainties. Let C and L be aligned camera and LiDAR positions, and σ_C, σ_L be calibrated positive position standard uncertainties (metres). Use inverse-variance weights w_C = 1/σ_C² and w_L = 1/σ_L². The combined coordinate is (w_C C + w_L L)/(w_C+w_L), applied to comparable axes only. This is not a Kalman filter; there is no motion model, temporal smoothing, covariance estimation or automatic uncertainty calibration. In planar mode only x is fused; available LiDAR y is retained separately from the camera.

By default weighted fusion is **off**: when both position estimates agree under the configured threshold, retain the LiDAR observation; when only one is available, retain that source with a single-source label. If two matched positions exceed the limit, mark disagreement and withhold the selected position instead of averaging inconsistent measurements. Downstream ankle-dependent events and displacements consume the selected tracks (no silent fallback to raw coordinates on a rejected observation). If no valid observations exist near a required event, the quantity is unavailable. Agreement is not proof of anatomical accuracy; both sensors can share systematic error.

### 4. Verification and outputs

The verification tab stores and exports:

- Independent contact candidates and per-source-pair IC/TO matching results, signed time differences, and unmatched candidates.
- Load-cell/pressure force difference, matched timestamps, CoP difference where defined and per-check statuses.
- Selected ankle tracks, camera/LiDAR original matched coordinates and timestamps, absolute position difference, chosen source and agreement status.
- Summary counts of agreement, disagreement, unverified rows and matched observations, plus RMSE = sqrt(mean(Δ²)) for each available check (m, N or s according to the check). RMSE excludes unmatched rows and must be interpreted with coverage counts.
- Per-cycle verification audit of all supporting observations in the cycle interval, including bilateral contact disagreements, unmatched or unverified contact events, ankle conflicts/single-source observations and force/CoP conflicts. These counts are not a validated confidence score.
- Configured tolerances, time offsets, fusion mode and supplied uncertainties. An overview warning identifies detected sensor disagreement.

The exported session JSON includes the processed pose, standalone LiDAR tracks, force and pressure frames, selected ankle tracks, independent contact candidates, event comparison, verification summary, per-cycle audit and parameters alongside existing gait cycles, events and angles. Corresponding tables can also be exported as CSV from the verification tab. All tables are local research outputs. No automatic diagnosis, clinician approval workflow, reference gold-standard validation or certified final report is implemented. The synthetic unit tests check numerical logic, missing data and conflict handling, not accuracy on people.

## LiDAR architecture: one scanner versus two

The prototype design currently specifies **one stationary ankle-height 2D LiDAR** with cameras covering the full-body motion. The original alternative was two opposing-side scanners around ankle height (approximately 15–20 cm above the floor), to reduce one-leg occlusion. The one-scanner configuration is a provisional budget/simplicity decision, not a conclusion that the second scanner is unnecessary. One scanner reduces sensor cost, mounting and extrinsic calibration, clock synchronisation and cross-scanner association requirements. It can see both legs when neither is occluded; it cannot see through a nearer leg, clothing, footwear or an obstacle. Camera tracking may fill some gaps but cannot restore unseen LiDAR observations. Validate range/angle accuracy, left/right assignment, coverage and occlusion across the intended walkway before deciding whether a second scanner is needed.

**Current software contract:** upload one processed LiDAR track CSV with `time_s,foot,x_m,y_m` and unique (time_s,foot) rows. Both left and right feet can be present; two feet are not two scanners. The existing parser has one offset and no scanner identifier. There is no single- or dual-scanner raw device driver, IOTA point-cloud implementation, automatic extrinsic calibration or dual-scanner fusion. A two-scanner system may feed the current application only if external software has already aligned clocks and coordinates, resolved identities and merged overlapping measurements into one valid track; do not concatenate duplicate observations. Native dual-scanner support would require separate input streams with scanner IDs and clock offsets, calibrated rigid transforms to world coordinates, point/track association, overlap and occlusion handling, scanner-specific uncertainties and provenance, and tests against reference measurements before combining with camera data.

The current code implements camera/LiDAR track fusion, not LiDAR-to-LiDAR fusion. A second scanner should be considered if prototype tests show persistent blind spots or unacceptable missed or inaccurate ankle tracks, rather than added solely to increase the sensor count.
