---
name: dataset-conversion
description: Help a contributor convert hospital robotics data (HDF5, Zarr, ROS bags, CSV plus frames) into the LeRobot v3.0 dataset format accepted by Open-H-Hospital. Use when asked to convert, format, or prepare data for submission.
---

# Dataset Conversion

Convert contributor source data into a LeRobot format v3.0 dataset ready for Open-H-Hospital submission. Use the pinned package `lerobot[dataset]==0.6.0` (Python >= 3.12; the `[dataset]` extra is required, and the package version and the dataset format version are separate versioning schemes). Target layout: `meta/info.json` (codebase_version "v3.0"), `meta/stats.json`, `meta/tasks.parquet`, `meta/episodes/chunk-*/file-*.parquet`, data files that aggregate multiple episodes at `data/chunk-*/file-*.parquet`, and videos at `videos/<camera_key>/chunk-*/file-*.mp4`.

## Procedure

### 1. Inventory the source data

Establish before writing any code: directory layout and file formats; the streams present (video, kinematics, LiDAR, IMU, force/torque, maps, labels, language); sample rate of each stream; timestamp representation (units, epoch vs relative, clock source, dtype); physical units of state and action channels; and how episode boundaries are defined (one file per episode, an `episode_ends` array, bag boundaries, or something else).

### 2. Establish synchronization

Streams must share a common relative time base before conversion. The repo ships no synchronization scripts; the method is described in the README ("Synchronization"):

- Choose a reference stream, usually the camera, and resample the other streams onto its frame times: linear interpolation for continuous or positional fields, spherical linear interpolation (Slerp) for quaternions, zeroth-order hold for categorical or slowly-changing metadata.
- Measure constant offsets between streams (frame-grabber or encoder latency) and remove them before pairing, for example by sine-fitting a periodic motion that both streams observe and taking the offset from the phase difference.
- Align messages across streams within a slop tolerance and record it as `tolerance_s`.

Two timelines apply. (1) The canonical LeRobot `timestamp` column is the FRAME timeline: the library always writes `frame_index / fps` and does not accept explicit per-frame values, so streams must be captured or resampled at a fixed rate before conversion, which is what this synchronization step must deliver. (2) Ground-truth capture clocks are preserved losslessly as the pass-through feature `observation.meta.host_stamp_ns` (int64, Unix-epoch nanoseconds, one per frame). Beware unit mixups in sources (ROS `header.stamp` and many device SDKs are nanoseconds; others are seconds): convert to int64 nanoseconds for the meta feature.

### 3. Write the converter

The repo ships no converters (those of Open-H-Embodiment were removed as surgery-specific). Write one with the LeRobot library, whatever the source layout (per-episode HDF5 files, a Zarr store with an `episode_ends` array, ROS bags, CSV plus image frames):

- `LeRobotDataset.create(repo_id=..., robot_type=..., fps=..., use_videos=True, features={...})` with the features of step 4 (examples in the README, "Robot-Specific Features").
- Per frame `dataset.add_frame({...})` with every feature and the episode's `task` text; per episode `dataset.save_episode()`; at the end `dataset.finalize()`.
- After `finalize()`, add the files LeRobot does not write: `meta/README.md`, `meta/calibration/`, the robot description, and for mobile robots `meta/maps/` and `meta/lidar_scans/`.
- For large datasets pass `image_writer_processes` (10 to 16) and `image_writer_threads` (15 to 20) to `LeRobotDataset.create`: parallel video encoding is about three times faster.

### 4. Map streams to the feature-naming conventions

- `action` (required) is the command as issued, `observation.state` (required) what was measured; name every dimension and never store one as a copy of the other.
- Manipulators: `action` holds commanded absolute Cartesian end-effector setpoints, `[x_m, y_m, z_m, qx, qy, qz, qw, gripper]` per arm (one block per arm on multi-arm platforms): positional setpoints (target poses and gripper angles), not velocities. `observation.state` is the measured pose, same layout. If the source records only joint space, derive the Cartesian pose via forward kinematics (URDF or DH parameters) before conversion.
- Mobile bases without a manipulator: `action` is the commanded base velocity with names the validator recognises (`cmd_forward`, `cmd_lateral`, `cmd_yaw`, or `vx`, `vy`, `wz`); the measured pose in the map frame is `observation.pose` (`[x, y, z, qx, qy, qz, qw]`, NaN where no pose exists, e.g. in an elevator); recommended are `observation.meta.base_velocity`, `observation.meta.executed_action`, `observation.meta.imu`, `observation.meta.safety_event`. Mobile manipulators and humanoids provide both.
- `observation.meta.action_source`: who was in control on each frame (manual / autonomous / overridden).
- Venue geometry (mobile robots): inside the dataset root at `meta/maps/<segment>/map_3d.pcd`, `map_2d.png` with `map_2d.yaml`, `meta/maps/segments.json`, `meta/lidar_scans/` (README "Venue Maps"). Folders beside the root do not count.
- `observation.meta.joint_positions`: optional joint-space kinematics. Auxiliary streams live under `observation.meta.<field>` and are never concatenated into `observation.state`.
- `observation.images.<view>`: each camera stream (examples: `observation.images.front`, `observation.images.back`, `observation.images.wrist`, `observation.images.room`).
- `observation.meta.<field>`: per-frame metadata (examples: `observation.meta.force_torque`, `observation.meta.attachment` for a towed cart or carried payload). Mounting transforms of cameras and LiDAR go to `meta/calibration/camera_extrinsics.json`.
- Camera intrinsics: static, so store them once as a file, `meta/calibration/camera_intrinsics.json`, keyed by camera feature name (OpenCV pinhole `fx`/`fy`/`cx`/`cy` in pixels, resolution, distortion model and coefficients), NOT a per-frame feature. Static, dataset-level calibration lives in `meta/calibration/` files; per-frame signals stay as `observation.meta.*` features. Encouraged for calibrated optical cameras (needed for depth, 3D, and stereo); write the file after `dataset.finalize()`. If intrinsics genuinely vary per frame (an optical or digital zoom), store them as a per-frame `observation.meta.camera_intrinsics` feature instead.
- `observation.meta.host_stamp_ns`: ground-truth capture clock, int64 Unix-epoch nanoseconds, one per frame (the canonical `timestamp` column is always `frame_index / fps`; see step 2). Add `observation.meta.<stream>_stamp_ns` variants (e.g., `observation.meta.kinematics_stamp_ns`) for streams captured on their own clocks.
- `instruction.text`: timestep-level language.

Quality bars (suggested): >= 20 Hz recommended, >= 15 Hz acceptable (a validator warning below it), >= 480p, MP4 video encoding.

### 5. Set metadata and splits

- Per-episode task text stating the task and target (examples: "Deliver the specimen box from ward 3 to the laboratory reception", "Pick up the supply bin and place it on the cart"), never a generic label.
- `robot_type` and `fps` in the dataset creation call.
- `tolerance_s` recording the synchronization tolerance (typical 0.1 s).
- Optional but encouraged: first-class `recovery` and `failure` splits alongside train/val/test, recorded as episode-index ranges under `splits` in `info.json` (README, "Splits").

### 6. Source already in LeRobot v2.1

Do not write a converter. Use the official conversion script that ships with LeRobot 0.6.0 (for local-only datasets add `--root <dataset_dir> --push-to-hub false`, where `--root` is the dataset directory ITSELF, the folder containing `meta/`, `data/`, `videos/`; conversion is in place, original preserved as a sibling `<name>_old`):

```bash
python -m lerobot.scripts.convert_dataset_v21_to_v30 --repo-id <id>
```

Before converting, drop or declare any parquet columns not listed in `meta/info.json` features (undeclared columns make the converted dataset unloadable), and note the converter does not carry over `meta/README.md` or `meta/calibration/`; add those after conversion.

v2.1 artifacts (`episodes.jsonl`, `episodes_stats.jsonl`, `tasks.jsonl`, `data/chunk-*/episode_*.parquet`) must not remain in the output.

### 7. Complete the dataset README

Fill out `templates/dataset_template.md` and place it as `README.md` inside the dataset's `meta/` directory. The synchronization section (method, per-stream sample rates, measured skew) is required, as are track and domain, demonstrated tasks, robotic platform, collection tier (real world, staged or simulation), site and environment (for mobile robots), total hours, and licence and de-identification status.

### 8. Validate and iterate

```bash
python scripts/validation/validate_dataset_submission.py <dataset_path> --verbose
```

Fix every ERROR and rerun until the report is clean; address WARNINGs where practical.

## Common pitfalls

- **Absolute epoch timestamps in the canonical column**: `timestamp` values near 1.7e9 are Unix epoch, not the relative frame timeline, a symptom of a hand-rolled writer. Datasets written through `LeRobotDataset.add_frame` get `frame_index / fps` automatically; epoch clocks belong in `observation.meta.host_stamp_ns`.
- **float32 timestamps**: float32 keeps only ~7 significant digits, so epoch-scale values lose all sub-second precision and per-frame deltas collapse to zero. This is why ground-truth clocks are stored as int64 nanoseconds in the meta feature, never in the float32 `timestamp` column.
- **Nanosecond/second unit mixups**: know the unit of every source clock before converting to the int64-ns meta feature; a canonical `timestamp` column 1e9 times too large makes video frame lookup select frame 0 forever.
- **Non-ASCII feature keys**: feature names must be plain ASCII, dot-separated, exactly matching the conventions in step 4; smart quotes or accented characters break loaders.
- **Joint-only kinematics**: a manipulator requires absolute Cartesian end-effector kinematics in `action` and `observation.state`. Joint-space data alone does not qualify; derive the Cartesian pose via forward kinematics before conversion and keep the joints at `observation.meta.joint_positions`.
- **Maps and scans beside the dataset root**: the validator counts them only inside the root, under `meta/maps/` and `meta/lidar_scans/`; it names what it finds beside the root so it can be moved.
- **Capture clocks as side files**: store them as the per-frame feature `observation.meta.host_stamp_ns`, not only as files beside the dataset.
- **Raw unlabeled video**: not accepted for Track A. Every episode needs task text stating the task and target. Video-only sources with inferred poses are a case-by-case exception decided by steering review, with the pose accuracy and derivation method documented in `meta/README.md`.
