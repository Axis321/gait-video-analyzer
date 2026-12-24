# Input contracts and mathematical methods

**Research only.** The software reports measured and model-derived research quantities, not diagnosis, treatment recommendations, Parkinson's stage, or validated clinical thresholds. Use consented, de-identified data and professional oversight. Verify accuracy against reference equipment before any clinical use.

## Coordinate and clock conventions

World x = forward walking direction, y = left, z = upward from the floor, in metres. Analyze straight walking in one direction per trial; exclude turns, missing coverage and multiple people. Timestamps in seconds use a common clock; supplied offsets are **added**. Recordings must be constant-rate; variable-frame-rate material must be appropriately resampled outside this application. Geometric calibration must correspond to the actual resolution, optics, floor plane and common reference frame. The UI does not perform intrinsic/extrinsic calibration or automatic hardware sync. Missing data are not zero; unobserved events are not replaced by normal percentages. Explicit zero force frames define unloaded feet.

### Uploaded measurements
| Input | Columns / format |
|---|---|
| Load-cell grid | time_s, cell_id, foot, x_m, y_m, force_n |
| Thin-film pressure matrix | time_s, cell_id, foot, x_m, y_m, pressure_kpa, area_m2, region |
| Alternative vertical force | time_s, left_n, right_n |
| Calibrated skeletal coordinates | time_s, foot, joint, x_m, y_m, z_m |
| Tracked LiDAR ankle points | time_s, foot, x_m, y_m |
| Video | One side view or 2–4 calibrated views, plus MediaPipe Pose Landmarker .task model |
| Previous session | Exported gait_cycles.csv |

foot = left/right (none permitted only for zero-valued grid cells); joint = shoulder/hip/knee/ankle/heel/toe; pressure region = heel/midfoot/forefoot/toes (none only for zero pressure). Include a labeled zero for each foot at every sensor frame even when unloaded. Cell IDs unique at a timestamp. Invalid or ambiguous foot assignment must be resolved upstream, including two feet on the same tile. A sensor pipeline must calibrate raw ADC values and assign channel identity, geometry, foot and pressure region. No raw scanner driver, automatic cell-to-foot association, live capture or network transmission is implemented here.

Multi-view JSON contains a cameras array matching the occupied video slots. Each camera has width_px, height_px, offset_s, P (a 3×4 camera projection matrix mapping world metres to undistorted pixels; positive depth) and optional K (3×3 intrinsics) and distortion (OpenCV coefficients). Use the actual calibration, not a fabricated matrix. Single-view entries instead require pixels_per_m, floor_v (vertical image coordinate of floor), forward_sign (+1 or -1), optional origin_u. Side-view measurements are planar and perspective-sensitive; no step width or calibrated 3D geometry. A supplied calibrated pose CSV can use either geometry, explicitly selected.

## Motion reconstruction
MediaPipe provides per-view pixel landmarks. Low confidence landmarks are omitted. For each joint and synchronized frame, at least two observations are required. Projection u = (P1·X)/(P3·X), v = (P2·X)/(P3·X); solve homogeneous equations (uP3 − P1)X = 0, (vP3 − P2)X = 0 via SVD, divide by homogeneous fourth coordinate. Negative depth, degenerate solutions and excessive reprojection error are rejected. Reprojection error alone does not establish anatomical accuracy. No one-camera inferred 3D is represented as calibrated 3D. Camera-based ankle/heel landmarks differ from physical anatomical joint centres.

For sagittal signed angles use atan2(det(a,b), dot(a,b)) of x,z segment vectors, converted to degrees. Hip: trunk-down to thigh-down; knee: shank-down to thigh-down; ankle: perpendicular forward reference to foot vector (heel to toe), positive dorsiflexion. Range of motion = maximum minus minimum observed angle. These are not full anatomical joint coordinate system angles.

## Eight-phase logic
Use vertical-force contact state with hysteretic onset/release thresholds; when absent, pressure-derived force or calibrated heel/toe height is an explicitly weaker proxy. Initial contact (IC) is an event, not a timed interval. Never assume heel-first gait. A complete reference-foot cycle goes from its IC to next IC.

| Phase | End boundary |
|---|---|
| Initial contact | first observed force/contact event |
| Loading response | opposite foot exits contact |
| Midstance | reference heel rises from pressure unloading while forefoot loaded or camera height proxy |
| Terminal stance | opposite foot contacts |
| Pre-swing | reference foot exits contact |
| Initial swing | swinging ankle crosses supporting ankle horizontally, using time-aligned tracked LiDAR where available, otherwise camera data |
| Midswing | sagittal tibia reaches vertical tolerance or crosses vertical |
| Terminal swing | next IC |

All phase durations are end minus start. Phase percentage = duration / stride duration × 100; full distribution displayed only for complete ordered boundaries. If a limb never performs a canonical event (e.g. shuffling without heel rise), report unavailable instead of forcing a label. Partial phase time estimates remain identifiable. Gaps larger than the configured maximum invalidate the relevant cycle. Timing is sampled, not sub-frame accurate. Camera proxy contact is not force confirmation. Use validation trials to select thresholds, synchronization tolerance and event accuracy criterion.

## Spatiotemporal metrics
Stride time = next same-foot contact − reference contact. Stance = toe-off − contact; swing = next contact − toe-off. Single support = opposite initial contact − opposite release; total double support = initial weight acceptance + terminal transfer when all events exist. Step time = reference IC − preceding opposite IC. Step length = forward distance between the two heel locations at their respective contacts. Step width = absolute lateral distance, 3D only. Stride length = forward displacement of same heel at successive contacts. LiDAR ankle stride displacement is separately reported, not mislabeled heel stride length. Speed = stride length / stride time; average cadence estimate = 120 / mean stride seconds (assumes alternating steps). Mid-swing toe clearance = smallest reconstructed toe height within observed midswing. For asymmetry use 100 × |L−R| / ((|L|+|R|)/2); zero denominator undefined. Mean, sample SD and valid counts are reported. Turns, shuffling and overlapping contacts can make event estimates unavailable.

## Checkerboard and pressure mat
Proposed primary system: independently measured checkerboard load cells plus thin-film plantar pressure mat. Four-corner vertical force plates are a lower-resolution alternative, not a required additional plate. Six-axis force plates deferred. Mechanical integration must prevent bridging, missed support loads and cross-talk; use professionally engineered, calibrated and structurally validated equipment before anyone walks on it.

Vertical force Fz = sum(cell force). Pressure sensel force = pressure_kPa × 1000 × active area_m². CoP x = sum(Fi·xi)/sum(Fi) and likewise y; undefined when sum is zero. CoP is not centre of mass. CoP path = sum of distances between successive valid samples, excluding gaps/no contact; speed = path / corresponding elapsed time. Pressure contact area = sum of active areas for positive calibrated pressure (noise should be zeroed upstream). Peak pressure = maximum sensel pressure; regional force = sum of sensel forces by region. Regional peak-pressure-time integral = trapezoidal integral of the maximum pressure in that region at each timestamp; not the integral of every sensel. Heel-to-forefoot contact delay estimates first simultaneous heel and forefoot/toe loading, rather than claiming whole-foot contact. Impulse = trapezoidal integral of force; normalized force = 100 F/(mass × 9.80665). Mean loading rate = (peak force − force at detected contact) / time to peak. Load share = Fside/(FL+FR) or integrated impulses normalized to their sum. Vertical GRF is not instantaneous body weight. Load-cell and pressure-derived forces can be compared, not added (the same load would be counted twice). CoP from coarse tiles is a centroid approximation; a pressure mat gives finer spatial sampling.

## Cross-sensor verification and fusion

See the detailed Sensor fusion and cross-validation section of README.md. The software checks independently detected IC/TO candidates, load/pressure force and CoP, and comparable horizontal ankle coordinates. It preserves primary force events with verification status, rejects conflicting ankle samples, and optionally combines agreeing calibrated ankle positions with supplied inverse-variance weights. The session export includes audit tables, source labels and settings. These checks are not clinical validation.

## Deferred considerations
- OpenSim integration, subject-specific scaling and inverse dynamics.
- Six-axis force plate measurement and external-force assignment, including horizontal GRFs and moments. Do not set absent components to zero as if measured.
- Surface EMG for accessible muscle electrical activity; not a direct muscle-force measurement.
- Validated static optimization or other muscle-force/activation estimates, joint loading and 3D muscle visualization. Do not infer muscle weakness or treatment decisions from video alone.
- Hardware streaming, synchronized cameras/TV, acquisition on Raspberry Pi 5 and ESP32-P4 results tablet; actual performance and runtime compatibility remain untested.
- Live LiDAR acquisition, automatic extrinsic calibration and automatic pressure region association.
- Structural validation, sensor calibration, test–retest reliability, measurement uncertainty, clinical reference protocol and data governance.

References: [AAPM&R normal gait biomechanics](https://now.aapmr.org/biomechanics-normal-gait/), [Gait Analysis Using Wearable Sensors](https://pmc.ncbi.nlm.nih.gov/articles/PMC3304165/), [2D LiDAR gait study](https://pubmed.ncbi.nlm.nih.gov/33430161/), [OpenSim static optimization](https://opensimconfluence.atlassian.net/wiki/spaces/OpenSim/pages/53085189/Working%2Bwith%2BStatic%2BOptimization), [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker).


## Offline LiDAR tracking

Based on the inertia principle in [Yoon et al. §2.3](https://doi.org/10.3390/s21020414). The circle fit, thresholds, dual-scanner association and stationary-bout rules are project choices. Published validation does not transfer.

Example geometry only. Replace all values. World x follows walking direction and positive y points to the walker's left. One straight pass per upload. A single scanner uses only the first entry.

```json
{"scanners":[
  {"x_m":0,"y_m":0,"yaw_deg":0,"offset_s":0,"roi_m":[1,7,-0.6,0.6]},
  {"x_m":8,"y_m":0,"yaw_deg":180,"offset_s":0,"roi_m":[1,7,-0.6,0.6]}
],"sync_s":0.015,"merge_m":0.065,"hold_s":0.3}
```

1. Convert vendor data to metres and counterclockwise degrees from scanner +x. Group by sweep time in seconds. A zero range denotes a missing return. Preserve empty sweeps with a zero row. Add each offset. Rotate by yaw, translate by scanner location and crop to [xmin,xmax,ymin,ymax].
2. Find connected groups via KD-tree neighbours (link_m 0.045). Require three points, principal-axis span within min_m 0.045 and max_m 0.19, and minor/major singular value ratio at least bend 0.055. Fit circles by least squares. Accept radius 25–110 mm and radial SD up to 15 mm. These are ankle-centre proxies.
3. A defines output times. Greedily pair unused B scans within sync_s. Minimize total candidate distance by linear assignment within merge_m. Average matched centres and retain single-view candidates. B-only times outside A coverage are discarded. Audit includes clock skew and candidate counts.
4. Initialize from exactly two candidates separated laterally by at least 9 cm. Larger y is provisionally left. Minimize summed velocity-change norms over distinct assignments, including missing observations. Speed gate 5 m/s, prediction error gate 0.08 + 3.5 dt metres, missing penalty 4.5 m/s. Abstain for cost margins below 0.15 m/s. After hold_s reset both identities. Never export predicted points during occlusion.
5. Stationary bouts require ankle speed at most 0.22 m/s for at least 0.12 s. Median positions give alternating forward and lateral differences. Same-foot displacement divided by onset interval gives speed, 120 divided by that interval gives cadence. Gaps block comparisons. Review truncated bouts, starts, pauses, turns, crossed legs and label resets against video. Ankle stationarity cannot establish heel contact, toe-off or vertical clearance. These separate proxies never supply missing phase boundaries.

Validate on synchronized annotated scans. Check side swaps, dropout, centre error and event timing independently. Nearby objects, aids, sparse returns and merged legs can lead to false tracks. Keep scanner axes and time alignment consistent with the camera and floor data.
