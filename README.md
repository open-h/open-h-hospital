<div align="center">

# Welcome to Open-H Hospital!

[![Website](https://img.shields.io/badge/Open--H-Website-0A66C2?style=for-the-badge&logo=googlechrome&logoColor=white)](https://www.open-h.org/)
[![Discord](https://img.shields.io/badge/Discord-Join%20our%20community-7289DA?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/9ZNXKd9JH2)
[![RFP](https://img.shields.io/badge/RFP-Review_Here-FBCEB1?style=for-the-badge&logo=files&logoColor=white&labelColor=gray)](https://github.com/open-h/open-h-hospital/blob/main/assets/Open-H-Hospital-RFP-v2.docx.pdf)
[![RFP Submission Form](https://img.shields.io/badge/RFP-Submission_Form-FF4500?style=for-the-badge&logo=googleforms&logoColor=white&labelColor=gray)](https://forms.gle/ATCMp7ohuMm1DbBaA)

</div>

![Open-H Initiative](assets/openh_hospital_logo_v4_fatcross_v2.png)

> [!NOTE]
> **This repository is a WIP. Please check back regularly for updates.**

## Introduction

Welcome to Open-H-Hospital! Open-H-Hospital is a community effort to build open foundations for robotics-mediated hospital workflows.

The primary scope of Open-H-Hospital concerns datasets that inform workflows in, through, and around hospital spaces. Datasets that focus on the surgical field in laparoscopic robotic surgery or endoluminal surgery fall within the scope of the sibling Open-H initiatives: Open-H-Embodiment and Open-H-Endoluminal. Visit the [Open-H website](https://www.open-h.org/) for information on these initiatives as well as a general overview of Open-H.

A team may take part through either or both of two tracks (see the [RFP](https://github.com/open-h/open-h-hospital/blob/main/assets/Open-H-Hospital-RFP-v2.docx.pdf) for the requirements and the minimum hours per tier):

- **Track A, hospital robotics data**: synchronized recordings from robots working in a hospital setting, for example autonomous mobile robots delivering medications, supplies and specimens, mobile manipulators and humanoids restocking and handling material, robotic nursing assistants, cleaning and disinfection robots, and mobile radiology robots. Tiers: real world, staged (laboratory or mock hospital), simulation.
- **Track B, hospital workflow data**: annotated exocentric or egocentric video of the flow of patients, staff, equipment or supplies in or around a hospital, with time-aligned narration or description. Tiers: clinical, staged, simulation.

The data guidelines and tools below are for Track A datasets.

## 📣 Updates

- 🛠️ **Dec 18 2026:** The [dataset submission validation script](scripts/validation/validate_dataset_submission.py) is available: run it on your dataset before you submit (see [Dataset Validation](#-dataset-validation)). The data guidelines below and the [dataset README template](templates/dataset_template.md) now cover hospital robots, including mobile robots and [venue maps](#venue-maps-mobile-robots-that-scan-a-venue).
- 📆 **Dec 9 2026:** The Open-H-Hospital RFP response deadline has been extended to Jan 31, 2027. We will be scheduling a kickoff call for all interested contributors the 2nd week of January.
- 📄 **October 21 2026:** The [Open-H-Hospital RFP](https://github.com/open-h/open-h-hospital/blob/main/assets/Open-H-Hospital-RFP-v2.docx.pdf) is available for review!
- 🖋️ **October 23 2026:** Submit your proposal for Open-H-Hospital [using this form](https://forms.gle/VUmJ5CLhxQCKxZD66)!

## Get Help & Connect

- 💬 **Join our Discord**: [discord.gg/9ZNXKd9JH2](https://discord.gg/9ZNXKd9JH2) - Connect with other contributors, ask questions, and share your progress
- 🐛 **Report Issues**: Open an issue in this GitHub repository for bugs or feature requests
- 📧 **Direct Support**: Reach out through Discord for immediate assistance

<div align="center">

# Data Guidelines and Tools

</div>

## 🚀 LeRobot Installation

Before following this dataset preparation guide and running the validation script, install the required version of LeRobot:

### Required Versions: Python 3.12, LeRobot v0.6.0

Using conda (recommended — pins Python 3.12 and the dependencies of the validation script via [environment.yml](environment.yml)):

```bash
conda env create -f environment.yml
conda activate open-h-hospital
```

Or with pip:

```bash
pip install "lerobot[dataset]==0.6.0" av opencv-python-headless pandas pyarrow
```

*Note: LeRobot 0.6.0 requires Python >= 3.12, and the dataset tooling is provided by the `[dataset]` extra.*

### Version Clarification

- **LeRobot Package Version**: v0.6.0 (the Python library)
- **LeRobot Dataset Format**: v3.0 (the data structure specification)

These are separate versioning schemes. This guide uses LeRobot package v0.6.0 which supports the LeRobot dataset format v3.0.

## 📊 Data Formatting: Overview

To maintain uniformity and compatibility within the project, all data should adhere to the LeRobot dataset v3.0 format.

| Aspect | Guideline |
| :---- | :---- |
| **Hz (Suggested)** | ≥ 20 Hz recommended, ≥ 15 Hz acceptable |
| **Resolution (Suggested)** | ≥ 480p |
| **Label Granularity (Suggested)** | Task-level |
| **Storage Format** | [LeRobot dataset format](https://huggingface.co/docs/lerobot/lerobot-dataset-v3) (v3.0) |

## 📋 Data Requirements

For successful data integration and analysis, please ensure the following requirements are met:

* **README.md**: Complete the [README.md](templates/dataset_template.md) template and include it in your LeRobot dataset's `./meta` directory  
* **Synchronization Guarantees**: Provide clear documentation regarding the synchronization methods used for your dataset. Include this documentation in your [README.md](templates/dataset_template.md). Each row must pair a video frame with the commands and state of the same moment: the validator measures this from the content (see [Dataset Validation](#-dataset-validation)), because a regular `timestamp` column does not guarantee it.  
* **Timestamps**: The LeRobot v3.0 `timestamp` column is always computed as `frame_index / fps`, so resample/align your captures to the camera stream at a fixed rate before conversion (see [Synchronization](#-synchronization) below). Preserve the raw acquisition clock as a pass-through feature `observation.meta.host_stamp_ns` (`int64`, shape `(1,)`, Unix-epoch nanoseconds); if streams carry distinct clocks, add per-sensor variants such as `observation.meta.em_stamp_ns`.
* **Collection tier**: state in your README whether the data is real world, staged or simulation (the tiers of the RFP).
* **Kinematics**: `action` holds the command as issued and `observation.state` what was measured, each with named dimensions. Robots with a manipulator provide Cartesian end-effector kinematics; mobile bases provide the commanded base velocity, the measured pose and the measured velocity. See [Robot-Specific Features](#robot-specific-features).
* **Calibration and robot description**: camera intrinsics and mounting transforms, and a kinematic description of the robot (URDF, USD or DH parameters) under `meta/`.
* **Privacy**: de-identify people (HIPAA Safe Harbor or equivalent, GDPR for European contributors). If frames were anonymized, ship the per-frame masks under `meta/anonymization/`.
* **Camera Intrinsics (optical cameras)**: where you provide a calibrated RGB camera, include its intrinsics as a static calibration file at `meta/calibration/camera_intrinsics.json` (needed for depth, 3D reconstruction, and stereo). See [Camera Intrinsics](#camera-intrinsics).

## 🔧 Additional Fields

### Splits

The splits field is usually reserved for standard "train", "test", and "validation" splits. This information can be encoded by dataset authors in the `info.json` file, within the `splits` key:

```json
# ./meta/info.json
{
   ...
  "splits": {
      "train": "0:85",
      "val": "85:100",
      "test": "100:125"
  },
   ...
}
```

However, to accommodate recovery and failure examples, the "recovery" and "failure" keys should be added as needed. This will allow downstream users to easily identify these special examples:

```json
# ./meta/info.json
{
   ...
  "splits": {
      "train": "0:85",
      "val": "85:100",
      "test": "100:125",
      "recovery": "125:140",
      "failure": "140:150"
  },
   ...
}
```

The ranges are episode indices, so write the episodes of each split one after the other when you create the dataset.

### Robot-Specific Features

To stay consistent with core LeRobot functionality, the following features **should** be included in your dataset:

* **action**: The command as issued
* **observation.state**: The measured state of the robot
* **observation.images.xxx**: The video frame(s) from a provided view

*Note: the observation.state and observation.images.xxx naming convention is important to follow due to upstream LeRobot tools, like the data visualization module.*

Name every dimension of `action` and `observation.state`, and keep them separate: `action` must not be a copy of the measured state. Store any further per-frame data that helps downstream developers under the **observation.meta.xxx** naming convention (for example the control source, a force / torque sensor, or the cart a robot is towing) instead of a custom solution per field. This keeps the dataset compatible with the LeRobot spec.

#### Mobile Robot Dataset Example

A mobile base (AMR, delivery robot, robot dog) has no end effector: `action` is the commanded base velocity, and the measured pose and velocity are stored next to it.

```python
# Mobile robot dataset initialization example:
mobile_dataset = LeRobotDataset.create(
    repo_id=repo_id,
    use_videos=True,
    robot_type="unitree_go2w",
    fps=20,
    features={
        "observation.images.front": {
            "dtype": "video",
            "shape": (480, 640, 3),
            "names": ["height", "width", "channel"],
        },
        # ... one entry per camera: observation.images.back, .left, .right
        # The command as issued: base velocity in the robot frame (m/s, m/s, rad/s).
        "action": {
            "dtype": "float32",
            "shape": (3,),
            "names": ["cmd_forward", "cmd_lateral", "cmd_yaw"],
        },
        # Measured robot state, here orientation and IMU.
        "observation.state": {
            "dtype": "float32",
            "shape": (10,),
            "names": ["orientation_qx", "orientation_qy", "orientation_qz", "orientation_qw",
                      "imu_wx", "imu_wy", "imu_wz", "imu_ax", "imu_ay", "imu_az"],
        },
        # Measured pose in the map frame (from SLAM / odometry). NaN where there is no pose,
        # for example in an elevator.
        "observation.pose": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["pose_x", "pose_y", "pose_z", "pose_qx", "pose_qy", "pose_qz", "pose_qw"],
        },
        # Measured base velocity.
        "observation.meta.base_velocity": {
            "dtype": "float32",
            "shape": (3,),
            "names": ["v_forward_mps", "v_lateral_mps", "yaw_rate_radps"],
        },
        # Who was in control on this frame (manual / autonomous / overridden); state the coding
        # of the values in your README.
        "observation.meta.action_source": {
            "dtype": "float32",
            "shape": (1,),
            "names": ["action_source"],
        },
        # Capture clock of the video frame, Unix-epoch nanoseconds.
        "observation.meta.host_stamp_ns": {
            "dtype": "int64",
            "shape": (1,),
            "names": ["host_stamp_ns"],
        },
    }
)
```

Further recommended per-frame fields for mobile robots: `observation.meta.executed_action` (the command after safety layers), `observation.meta.imu` (if the IMU is not part of `observation.state`), `observation.meta.safety_event` (protective and emergency stops, collisions) and `observation.meta.attachment` (a towed cart or carried payload).

#### Manipulator Dataset Example

A robot with a manipulator provides absolute Cartesian end-effector kinematics: `action` is the commanded pose, `observation.state` the measured pose, both laid out `[x_m, y_m, z_m, qx, qy, qz, qw, gripper]` per arm (one block per arm for multi-arm platforms). A mobile manipulator or humanoid adds the base features of the example above.

```python
# Manipulator dataset initialization example:
manipulator_dataset = LeRobotDataset.create(
    repo_id=repo_id,
    use_videos=True,
    robot_type="franka_fr3",
    fps=20,
    features={
        "observation.images.wrist": {
            "dtype": "video",
            "shape": (480, 640, 3),
            "names": ["height", "width", "channel"],
        },
        "observation.images.room": {
            "dtype": "video",
            "shape": (480, 640, 3),
            "names": ["height", "width", "channel"],
        },
        # Commanded end-effector pose in the robot base frame (positional setpoint, not a velocity).
        "action": {
            "dtype": "float32",
            "shape": (8,),
            "names": ["x_m", "y_m", "z_m", "qx", "qy", "qz", "qw", "gripper"],
        },
        # Measured end-effector pose, same layout.
        "observation.state": {
            "dtype": "float32",
            "shape": (8,),
            "names": ["x_m", "y_m", "z_m", "qx", "qy", "qz", "qw", "gripper"],
        },
        # Joint positions are optional and auxiliary.
        "observation.meta.joint_positions": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6", "joint_7"],
        },
        # Optional wrist force / torque sensor.
        "observation.meta.force_torque": {
            "dtype": "float32",
            "shape": (6,),
            "names": ["fx", "fy", "fz", "tx", "ty", "tz"],
        },
        # Each frame carries the episode-level task text (the "task" entry of the frame passed to
        # dataset.add_frame). Where a task needs timestep-level instructions, add instruction.text.
        "instruction.text": {
            "dtype": "string",
            "shape": (1,),
            "description": "Natural language command for the robot"
        },
    }
)
```

#### Camera Intrinsics

Including camera intrinsics is encouraged wherever you provide a calibrated optical (RGB) camera: they are needed for depth, 3D reconstruction, and stereo triangulation.

Store intrinsics as a calibration file at **`meta/calibration/camera_intrinsics.json`**. If the instrinsics are not static, store them as a per-frame `observation.meta.<camera_name>.intrinsics` feature. This keeps a clean split: static, dataset-level calibration lives as a file under `meta/calibration/`, while per-frame signals stay as `observation.meta.*` features. Key the static file by camera feature name so a multi-camera rig records each stream:

```json
{
  "observation.images.room": {
    "model": "pinhole",
    "width": 224,
    "height": 224,
    "fx": 130.0, "fy": 130.0, "cx": 112.0, "cy": 112.0,
    "distortion_model": "opencv_radtan",
    "distortion_coeffs": [0.0, 0.0, 0.0, 0.0, 0.0]
  }
}
```

`fx`, `fy`, `cx`, `cy` are the OpenCV pinhole parameters in pixels; `distortion_model` names the model (for example `opencv_radtan` with coefficients `[k1, k2, p1, p2, k3]`, or `none` with an empty list for already-undistorted frames). Write the file after `dataset.finalize()`, so that the LeRobot writers do not overwrite it.

### Venue Maps (mobile robots that scan a venue)

DRAFT tiers, to be agreed. For data meant to support a 3D model of the venue (for example a map-conditioned world model), ship the venue geometry inside the dataset under `meta/`:

```
meta/maps/<segment>/map_3d.pcd      # REQUIRED: 3D point-cloud map (.pcd / .ply / .las / .laz / .e57), same world frame as observation.pose
meta/maps/<segment>/map_2d.png      # recommended: 2D occupancy map
meta/maps/<segment>/map_2d.yaml     #   resolution (m per pixel) and origin (map_2d_metadata.json is accepted too)
meta/maps/segments.json             # recommended: which pose frames belong to which segment (e.g. one per floor); elevator / unmappable stretches marked
meta/lidar_scans/                   # recommended: raw per-scan point clouds with timestamps (about every 0.1 s)
meta/people/                        # optional: person masks, tracks or 3D boxes
```

These files must be inside the dataset root, at the paths above: the root is what LeRobot loads and what is uploaded. Folders beside the root (for example `maps/` or `lidar_sidecar/` next to it) do not count; the validator reports the item as missing and names the folder it found, so it can be moved.

Also required for a venue model: RGB video, per-frame pose in the map frame (`observation.pose`: x, y, z, qx, qy, qz, qw), camera intrinsics and the mounting transforms of cameras and LiDAR relative to the pose origin. Recommended: three or more cameras, measured calibration with its error, `observation.meta.host_stamp_ns`, IMU, measured velocity and anonymization masks. The validator reports each item as present or missing (`validate_world_model_inputs`); missing required items are warnings, never errors. The map cannot be recovered reliably from video and poses alone, which is why it is required.

## ✅ Best Practices

Following these best practices will help ensure the highest quality of contributed data:

### Dataset Dimensions for Diversification

During data collection, it is advised to diversify as many of the following dimensions as possible:

* **Camera Position / Angle**  
* **Target Object** (e.g., different supply bins, trays, carts, specimen containers)  
* **Lighting Conditions**  
* **Spatial Layout** (e.g., different routes, floors, wards and room layouts; objects placed in various locations)  
* **People and Traffic** (e.g., empty corridors, busy corridors, shift changes)  
* **Robot Embodiment** (if multiple robots were used)  
* **Task Execution** (e.g., different ways of doing the same task; reversing, sideways motion and turning in place for mobile bases)  
* **Background / Scene**

### Recovery Examples

While collecting high-quality "expert" demonstrations is essential, we recommend also considering the inclusion of **recovery** and **failure** examples in your dataset to improve policy robustness—especially for safety-critical settings like a working hospital.

Recovery demonstrations begin from states where the robot might fail, either based on actual policy rollouts or imagined failure scenarios, and show how to recover and complete the task successfully. This is conceptually similar to [DAgger-style](https://imitation.readthedocs.io/en/latest/algorithms/dagger.html) data collection but done offline during data collection rather than in online policy rollouts. For example, if you expect the robot to drop a supply bin, misgrasp a tray or stop in front of a blocked corridor, you can start at that state and demonstrate how to recover from it. These examples can help the policy learn corrective behavior rather than compounding its own mistakes.

Additionally, failure demonstrations (e.g., attempts where the robot does not complete the task) can also be valuable, especially for out-of-distribution detection or for training policies that distinguish successful from unsuccessful behaviors. However, it is important to clearly label these failures, so that the model does not accidentally learn to reproduce them.

Including recovery and failure demonstrations is not strictly necessary for every dataset or task, but we suggest it as a way to help policies generalize better and handle edge cases more gracefully.

#### 📹 Example Video: Recovery Demonstrations

Here's an example video showing regular and recovery demonstrations during data collection:

[![Recovery Demonstrations Example](https://img.youtube.com/vi/0_HClbiKm8Q/maxresdefault.jpg)](https://www.youtube.com/watch?v=0_HClbiKm8Q)
*Click to watch: Recovery Demonstrations in Action*

## ⏱ Synchronization

Robotic platforms carry several sensors (cameras, LiDAR, IMU, joint encoders, force / torque sensors) that run at different rates and on different clocks. Each row of the dataset must pair a video frame with the commands and state of the same moment:

- **Choose a reference stream**, usually the camera, and resample the other streams onto its frame times at a fixed rate: linear interpolation for continuous values, spherical linear interpolation (Slerp) for quaternions, zero-order hold for categorical or slowly changing values.
- **Measure constant offsets between streams** (for example the latency of a frame grabber or of a video encoder) and remove them before pairing. One way: make the robot perform a periodic motion that both streams observe, fit a sinusoid to each and take the offset from the phase difference; two recordings at different frequencies resolve the ambiguity of one period.
- **Keep the raw capture clocks** as `observation.meta.host_stamp_ns` and `observation.meta.<stream>_stamp_ns`, so the pairing can be checked and redone later.
- **Describe the method** in your dataset README, with the sample rates and the measured skew.

The validator then measures the pairing from the content (see [Dataset Validation](#-dataset-validation)).

## 🔄 Conversion

Write the dataset with the LeRobot library: `LeRobotDataset.create(...)` with your features (see the examples above), `dataset.add_frame(...)` per frame, `dataset.save_episode()` per episode and `dataset.finalize()` at the end. Add `meta/README.md`, the calibration files and, for mobile robots, the venue maps after `finalize()`.

For large datasets, video encoding is faster in parallel: pass `image_writer_processes` (for example 10 to 16, depending on the CPU cores) and `image_writer_threads` (for example 15 to 20) to `LeRobotDataset.create`.

A dataset in the older LeRobot format v2.1 is converted with the utility shipped in LeRobot 0.6.0:

```bash
python -m lerobot.scripts.convert_dataset_v21_to_v30 --repo-id=<user/dataset>
```

## 📚 Additional Resources

- [LeRobot Documentation](https://huggingface.co/docs/lerobot/lerobot-dataset-v3)
- [Dataset Template](templates/dataset_template.md)
- [Validation Script](scripts/validation/validate_dataset_submission.py)

## 🤝 Contributing

We welcome contributions from the community! Please ensure your data follows the guidelines outlined in this document and includes proper documentation using our [dataset template](templates/dataset_template.md).

### ✅ Dataset Validation

Before submitting your dataset, run the provided validation script to ensure compliance with Open-H and LeRobot standards. This local script checks for correct directory structure, metadata, data quality, and more.

To run the validation script:

```bash
python scripts/validation/validate_dataset_submission.py /path/to/your/dataset          # add -v to see every check
```

It reports ERROR (must fix), WARNING (should fix), INFO and SUCCESS, and exits with 1 if any error remains. Point it at the dataset root, the folder that contains `meta/`, `data/` and `videos/`; a delivery of several datasets is validated one root at a time. Errors are a missing LeRobot file (`meta/info.json`, `meta/stats.json`, `meta/tasks.parquet`, `meta/episodes/`), a missing `meta/README.md`, a missing `action` or `observation.state`, broken timestamps or videos, and a failed lag check. Besides structure and metadata it checks:

- **Capture clocks**: `observation.meta.host_stamp_ns` and per-stream `*_stamp_ns` only increase, have no gaps, and agree within one frame; repeated frames stay below 0.1 %.
- **Calibration**: camera intrinsics (including fisheye models) and extrinsics, robot description (URDF, USD or DH parameters). A rig layout (`meta/camera_calibration.json`, `meta/sensor_transforms.json`) is read too.
- **State and action**: named dimensions, `action` separate from the measured state, no NaN, unit quaternions, a per-frame control source (`observation.meta.action_source`); for mobile bases, command coverage and commanded vs measured velocity.
- **Anonymization**: per-frame masks of anonymized pixels, if any were anonymized.
- **Venue-model data** (mobile robots): the tiers of [Venue Maps](#venue-maps-mobile-robots-that-scan-a-venue) and the pose quality (finite, unit quaternions, the robot actually moved). Warnings only.
- **Video-command lag**: decodes the video and measures how long the image's motion follows the motion of the commands. It catches frames stored with commands from a different time, which has happened in released data with perfectly regular timestamps. For position commands (manipulators), the video ahead of the commands, a lag that drifts, or a lag that varies across episodes is an error. For velocity commands (mobile bases) the lag is measured and reported but not judged, except video clearly ahead of the commands, which is a warning. It needs stretches of active, varied motion (at least 15 s per minute of recording); otherwise the result is INCONCLUSIVE.

The lag check decodes video and can take several minutes on large datasets. Useful options: `--lag-json readings.json` (every reading), `--lag-camera observation.images.<view>`, `--lag-max-segments N`, `--skip-sync-check`. If your system has a verified delay outside the default band, set `--lag-median-pass LOW,HIGH` and state the delay in your `meta/README.md`.

This tool helps identify common issues before submission and ensures your dataset can be easily integrated.

---

*This guide is part of the Open-H Initiative, working towards advancing healthcare and life sciences innovation through open collaboration and high-quality datasets.*
