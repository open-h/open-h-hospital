<div align="center">

# Welcome to Open-H Hospital!

[![Website](https://img.shields.io/badge/Open--H-Website-0A66C2?style=for-the-badge&logo=googlechrome&logoColor=white)](https://www.open-h.org/)
[![Discord](https://img.shields.io/badge/Discord-Join%20our%20community-7289DA?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/9ZNXKd9JH2)

<!--

[![Dataset Explorer](https://img.shields.io/badge/Dataset-Explore%20the%20data-FF6B6B?style=for-the-badge)](https://open-h.github.io/open-h-embodiment/)
[![arXiv](https://img.shields.io/badge/arXiv-2604.21017-B31B1B?style=for-the-badge&logo=arxiv&logoColor=white)](https://arxiv.org/abs/2604.21017)
[![License](https://img.shields.io/badge/License-OpenMDW--1.1-4CAF50?style=for-the-badge)](https://github.com/OpenMDW/OpenMDW/blob/main/1.1/LICENSE.OpenMDW-1.1)
[![Hugging Face Dataset](https://img.shields.io/static/v1?label=Hugging%20Face&message=Dataset%20live&color=yellow&style=for-the-badge&logo=huggingface)](https://huggingface.co/datasets/nvidia/PhysicalAI-Robotics-Open-H-Embodiment)

-->

</div>

![Open-H Initiative](assets/openh_hospital_logo_v4_fatcross_v2.png)

> [!NOTE]
> **This repository is a WIP. Please check back regularly for updates.**

## Introduction

Welcome to Open-H-Hospital! Open-H-Hospital is a community effort to build open foundations for robotics-mediated hospital workflows.

The primary scope of Open-H-Hospital concerns datasets that inform workflows in, through, and around hospital spaces. Datasets that focus on the surgical field in laparoscopic robotic surgery or endoluminal surgery fall within the scope of the sibling Open-H initiatives: Open-H-Embodiment and Open-H-Endoluminal. Visit the [Open-H website](https://www.open-h.org/) for information on these initiatves as well as a general overview of Open-H.

## 📣 Updates

- 📆 **Dec 9 2026:** The Open-H-Hospital RFP response deadline has been extended to Jan 31, 2027. We will be scheduling a kickoff call for all interested contributors the 2nd week of January.
- 📄 **October 21 2026:** The [Open-H-Hospital RFP](https://github.com/open-h/open-h-hospital/blob/main/assets/Open-H-Hospital-RFP-v1.docx.pdf) is available for review!
- 🖋️ **October 23 2026:** Submit your proposal for Open-H-Hospital [using this form](https://forms.gle/VUmJ5CLhxQCKxZD66)!

## Get Help & Connect

- 💬 **Join our Discord**: [discord.gg/YZEhNcTHtc](https://discord.com/invite/XUMFpuNrv) - Connect with other contributors, ask questions, and share your progress
- 🐛 **Report Issues**: Open an issue in this GitHub repository for bugs or feature requests
- 📧 **Direct Support**: Reach out through Discord for immediate assistance

<div align="center">

# Data Guidelines and Tools

</div>

## 🚀 LeRobot Installation

Before using the conversion scripts and following this dataset preparation guide, install the required version of LeRobot:

### Required Versions: Python 3.12, LeRobot v0.6.0

Using conda (recommended — pins Python 3.12 and all conversion-script dependencies via [environment.yml](environment.yml)):

```bash
conda env create -f environment.yml
conda activate open-h-embodiment
```

Or with pip:

```bash
pip install "lerobot[dataset]==0.6.0"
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
* **Timestamps**: The LeRobot v3.0 `timestamp` column is always computed as `frame_index / fps`, so resample/align your captures to the camera stream at a fixed rate before conversion (see the synchronization section below). Preserve the raw acquisition clock as a pass-through feature `observation.meta.host_stamp_ns` (`int64`, shape `(1,)`, Unix-epoch nanoseconds); if streams carry distinct clocks, add per-sensor variants such as `observation.meta.em_stamp_ns`.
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

*See the following example:*  
[custom_lerobot_split.py](scripts/conversion/custom_lerobot_split.py)

### Healthcare-Specific Features

In a LeRobot dataset for healthcare robotics, store any additional healthcare-specific parameters like surgical tool type (e.g., forceps, scalpel) to track tool usage and dynamics, or ultrasound parameters (e.g., probe frequency, gain, depth) to capture imaging settings. These additional dataset features should be stored in a dataset's observations for structured access. This structuring will ensure forwards and backwards compatibility with the LeRobot spec, as opposed to creating a custom solution for each unique field that needs to be recorded for a specific domain.

To maintain consistency with core LeRobot functionality, the following features **should** be included in your dataset:

* **action**: The action to be executed  
* **observation.state**: The current state of the robot  
* **observation.images.xxx**: The video frame(s) from a provided view

*Note: the observation.state and observation.images.xxx naming convention is important to follow due to upstream LeRobot tools, like the data visualization module.*

To accommodate additional healthcare-specific data that is helpful to downstream developers, we encourage collaborators to use the **observation.meta.xxx** naming convention. Example usage is below:

#### Surgical Dataset Example

```python
# Surgical dataset initialization example:
surgical_dataset = LeRobotDataset.create(
    repo_id=repo_id,
    use_videos=True,
    robot_type="mira",
    fps=20,
    features={
        "observation.images.endoscope": {
            "dtype": "video",
            "shape": (224, 224, 3),
            "names": ["height", "width", "channel"],
        },
        # observation.state is the primary state key, however, additional state representations
        # can be included as well. So, additional features such as observation.cartesian_state,
        # observation.joint_velocities can be included as well.
        "observation.state": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6", "joint_7"],
        },
        "action": {
            "dtype": "float32",
            "shape": (6,),
            "names": ["x", "y", "z", "roll", "pitch", "yaw"],
        },
        # For surgical robotic tasks, the tools used can change for each recorded demonstration.
        # To account for this, we encourage collaborators to include the observation.meta.tool field.
        "observation.meta.tool": {
            "dtype": "string",
            "shape": (1,),
            "names": ["debakey_forceps"],
        },
        # Episode-level instructions can be easily included during dataset creation using
        # dataset.add_episode(..., task="task here"). However, some procedures require
        # timestep-level instructions. To address this, we encourage collaborators to add
        # the instruction.text feature to each timestep.
        "instruction.text": {
            "dtype": "string",
            "shape": (1,),
            "description": "Natural language command for the robot"
        },
    }
)
```
<!--

#### Ultrasound Dataset Example

```python
# Ultrasound dataset initialization example:
ultrasound_dataset = LeRobotDataset.create(
    repo_id=REPO_NAME,
    root=ROOT,
    robot_type=meta_dict.get('robot_type', 'panda'),
    fps=int(meta_dict.get('fps', 30)),
    use_videos=True,  # use video by default
    features={
        "observation.images.ultrasound": {  # ultrasound images
            "dtype": "video",
            "shape": (256, 256, 3),
            "names": ["height", "width", "channels"],
        },
        "observation.images.tpv_camera": {  # third person view
            "dtype": "video",
            "shape": (256, 256, 3),
            "names": ["height", "width", "channels"],
        },
        "observation.state": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6", "joint_7"],
        },
        "action": {
            "dtype": "float32",
            "shape": (6,),
            "names": ["x", "y", "z", "roll", "pitch", "yaw"],
        },
        # Some robotic ultrasound platforms may include a force sensor, below is an example of
        # how to include this information in the dataset.
        "observation.meta.force_torque": {
            "dtype": "float32",
            "shape": (6,),
            "names": ["fx", "fy", "fz", "tx", "ty", "tz"],
            "info": {
                "sensor": "wrist_ft",
                "units": "N + N m"
            }
        },
        # To capture all dimensions of the dataset, US acquisition settings should be recorded
        # under the observation.meta field.
        "observation.meta.probe_type": {
            "dtype": "string",
            "shape": (1,),
            # The value of probe_type should end with convex or linear, for instance:
            # f'{company}_{model}_{linear_or_convex}' -> Siemens_ACUSON_C51_convex
            "names": ["company_model_endwith'linear'_or_'convex'"],
        },
        # set "linear_fov_mm" to be 0, if using convex probe
        # set "convex_radius_mm" and "convex_fov_deg" to be 0, if using linear probe
        "observation.meta.probe_acquisition_param": {
            "dtype": "float32",
            "shape": (6,),
            "names": ["center_frequency_mhz", "num_elements", "imaging_depth_cm",
                      "linear_fov_mm", "convex_radius_mm", "convex_fov_deg"],
        },
        # For third person view camera: extrinsic calibration matrix with respect to the robot base
        "observation.meta.tpv_cali_mtx": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["tx_m", "ty_m", "tz_m", "qx", "qy", "qz", "qw"],
        },
        # For ultrasound probe, spatial calibration matrix, ultrasound probe's TCP with respect
        # to the robot's end effector
        "observation.meta.prob_cali_mtx": {
            "dtype": "float32",
            "shape": (7,),
            "names": ["tx_m", "ty_m", "tz_m", "qx", "qy", "qz", "qw"],
        }
    },
    image_writer_processes=16,
    image_writer_threads=20,
    tolerance_s=0.1,
)
```

[See additional ultrasound dataset configuration example](scripts/conversion/hdf5_to_lerobot.py)

-->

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

`fx`, `fy`, `cx`, `cy` are the OpenCV pinhole parameters in pixels; `distortion_model` names the model (for example `opencv_radtan` with coefficients `[k1, k2, p1, p2, k3]`, or `none` with an empty list for already-undistorted frames). A reference writer, `write_camera_intrinsics()`, is provided in [hdf5_to_lerobot.py](scripts/conversion/hdf5_to_lerobot.py); call it after `dataset.finalize()`.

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
* **Target Object** (e.g., different phantom models, suture types)  
* **Lighting Conditions**  
* **Spatial Layout** (e.g., placing the target suture needle in various locations)  
* **Robot Embodiment** (if multiple robots were used)  
* **Task Execution** (e.g., different techniques for the same task)  
* **Background / Scene**

### Recovery Examples

While collecting high-quality "expert" demonstrations is essential, we recommend also considering the inclusion of **recovery** and **failure** examples in your dataset to improve policy robustness—especially for safety-critical domains like surgical robotics.

Recovery demonstrations begin from states where the robot might fail, either based on actual policy rollouts or imagined failure scenarios, and show how to recover and complete the task successfully. This is conceptually similar to [DAgger-style](https://imitation.readthedocs.io/en/latest/algorithms/dagger.html) data collection but done offline during data collection rather than in online policy rollouts. For example, if you expect the robot to drop a tool or misgrasp tissue, you can start at that state and demonstrate how to recover from it. These examples can help the policy learn corrective behavior rather than compounding its own mistakes.

Additionally, failure demonstrations (e.g., attempts where the robot does not complete the task) can also be valuable, especially for out-of-distribution detection or for training policies that distinguish successful from unsuccessful behaviors. However, it is important to clearly label these failures, so that the model does not accidentally learn to reproduce them.

Including recovery and failure demonstrations is not strictly necessary for every dataset or task, but we suggest it as a way to help policies generalize better and handle edge cases more gracefully.

#### 📹 Example Video: Recovery Demonstrations

Here's an example video showing regular and recovery demonstrations during data collection:

[![Recovery Demonstrations Example](https://img.youtube.com/vi/0_HClbiKm8Q/maxresdefault.jpg)](https://www.youtube.com/watch?v=0_HClbiKm8Q)
*Click to watch: Recovery Demonstrations in Action*

## 🔄 Collection Examples

The following code snippets demonstrate how to process streams of data and perform post-processing for time synchronization.

*Note: This is just an example, it is understood every institution will likely have their own process*

### Processing Data Streams

The medical robotic platforms used for data collection typically consist of multiple sensors, including cameras, joint encoders, force/torque sensors, ultrasound imagers, etc. It is essential to synchronize these data streams when recording datasets for robot learning. In most cases, we assume that if the setup remains unchanged, the time offset between different data streams is constant. The following snippets show how to parse, synchronize, and extract data recorded using ROS1's rosbag tool.

We take the temporal synchronization between ultrasound images and the end-effector pose as an example. The typical calibration process includes the following steps:

**Step 1: Recording the synchronized motion**  
Command the robot to periodically compress and decompress a phantom vertically, and record both the end-effector poses and the corresponding ultrasound images using ROS1's rosbag tool. The ultrasound view should contain a distinct visual keypoint that can be easily labeled or tracked using standard algorithms. If using cameras, placing an ARUCO or other marker and tracking its pixel coordinates over time is a good alternative. Then, parse the recorded .bag file to extract the timestamped data streams:  
[rosbag_parsing.py](scripts/synchronization/rosbag_parsing.py)

**Step 2: Estimating time offset via sinusoidal fitting**  
To compute the time offset between streams, we exploit the periodic nature of the motion. The basic idea is: 

- Fit a sinusoidal curve to the vertical translation of the end-effector and to the pixel coordinates of the visual keypoint in the imaging view.   
- Estimate the phase shift between the two fitted sinusoids.  
- Compute the time offset from the phase difference with motion frequency.

[temp_cali.py](scripts/synchronization/temp_cali.py)

Note: This method produces two possible offset values due to the cyclic nature of the phase. You can resolve the ambiguity using prior knowledge. For example, ultrasound images are typically delayed relative to the pose stream because they are acquired via a frame grabber. Alternatively, you can collect two recordings with different motion frequencies, which helps disambiguate the offset direction.

Once the time offset between the streams is estimated, you have two options to apply synchronization:

- **Real-time correction**: Adjust timestamps of the data streams and publish new ROS topics with corrected timing. Then, these synchronized topics can be recorded during the demonstration.  
- **Post-processing correction**: Apply the synchronization offline, during data processing, by aligning timestamps based on the estimated offset (see below).

### Post-Processing for Time Synchronization

In practice, different sensors may operate at different sampling frequencies. Therefore, one data modality should be chosen as the reference signal, and the other streams are aligned to it. For robotic ultrasound, we typically align all data to the ultrasound image stream, applying the time offset estimated in the preprocessing step. Below is an example of how to perform this synchronization in post-processing:  
[post_sync.py](scripts/synchronization/post_sync.py)

## 🔄 Conversion Examples

If you have existing datasets in other formats, use the following code snippets to convert them to the LeRobot format.

### HDF5 to LeRobot Conversion

[hdf5_to_lerobot.py](scripts/conversion/hdf5_to_lerobot.py)

### Zarr to LeRobot Conversion

[zarr_to_lerobot.py](scripts/conversion/zarr_to_lerobot.py)

### DVRK Dataset Conversion

[dvrk_zarr_to_lerobot.py](scripts/conversion/dvrk_zarr_to_lerobot.py)

### ⚡ Performance Optimization

For large datasets, conversion performance can be significantly improved using parallel processing parameters. The `image_writer_processes` and `image_writer_threads` parameters can reduce conversion time by up to 3x. See the [conversion scripts documentation](scripts/conversion/README.md) for detailed configuration guidance.

## 📚 Additional Resources

- [LeRobot Documentation](https://huggingface.co/docs/lerobot/lerobot-dataset-v3)
- [Dataset Template](templates/dataset_template.md)
- [Conversion Scripts](scripts/conversion/)
- [Synchronization Scripts](scripts/synchronization/)

## 🤝 Contributing

We welcome contributions from the community! Please ensure your data follows the guidelines outlined in this document and includes proper documentation using our [dataset template](templates/dataset_template.md).

### ✅ Dataset Validation

Before submitting your dataset, run the provided validation script to ensure compliance with Open-H and LeRobot standards. This local script checks for correct directory structure, metadata, data quality, and more.

To run the validation script:

```bash
python scripts/validation/validate_dataset_submission.py /path/to/your/dataset          # add -v to see every check
```

It reports ERROR (must fix), WARNING (should fix), INFO and SUCCESS, and exits with 1 if any error remains. Besides structure and metadata it checks:

- **Capture clocks**: `observation.meta.host_stamp_ns` and per-stream `*_stamp_ns` only increase, have no gaps, and agree within one frame; repeated frames stay below 0.1 %.
- **Calibration**: camera intrinsics (including fisheye models) and extrinsics, robot description (URDF, USD or DH parameters).
- **State and action**: named dimensions, `action` separate from the measured state, no NaN, unit quaternions, a per-frame control source (`observation.meta.action_source`); for mobile bases, command coverage and commanded vs measured velocity.
- **Anonymization**: per-frame masks of anonymized pixels, if any were anonymized.
- **Video-command lag**: decodes the video and measures how long the image's motion follows the motion of the commands. It catches frames stored with commands from a different time, which has happened in released data with perfectly regular timestamps. The video ahead of the commands, a lag that drifts, or a lag that varies across episodes is an error. It needs stretches of active, varied motion (at least 15 s per minute of recording); otherwise the result is INCONCLUSIVE.

The lag check decodes video and can take several minutes on large datasets. Useful options: `--lag-json readings.json` (every reading), `--lag-camera observation.images.<view>`, `--lag-max-segments N`, `--skip-sync-check`. If your system has a verified delay outside the default band, set `--lag-median-pass LOW,HIGH` and state the delay in your `meta/README.md`.

This tool helps identify common issues before submission and ensures your dataset can be easily integrated.

---

*This guide is part of the Open-H Initiative, working towards advancing healthcare and life sciences innovation through open collaboration and high-quality datasets.*
