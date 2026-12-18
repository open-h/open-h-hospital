# AGENTS.md: Operating Guide for AI Agents

## Project Orientation

Open-H-Hospital is an open, multi-institution data initiative for hospital workflow robotics, led by NVIDIA and partner institutions. Its scope is data that informs workflows in, through and around hospital spaces: logistics and delivery, restocking and material handling, room turnover, nursing support, cleaning and disinfection, mobile radiology, and general-purpose mobile manipulation. Platforms include autonomous mobile robots (AMRs), delivery robots, mobile manipulators, humanoids, collaborative arms, robotic nursing assistants and cleaning robots. The data is meant to train world foundation models, vision-language models, vision-language-action models, world-action models and computer-vision expert models, and is released under OpenMDW-1.1. Datasets standardize on the LeRobot dataset format v3.0.

Data of the surgical field (laparoscopic robotic surgery, endoluminal surgery) is out of scope: it belongs to the sibling initiatives Open-H-Embodiment (github.com/open-h/open-h-embodiment) and Open-H-Endoluminal (github.com/open-h/open-h-endoluminal). This repo was started as a copy of Open-H-Embodiment; text, examples or scripts that speak of surgery, ultrasound, dVRK, in-vivo / ex-vivo tiers or a "v2" are leftovers from it, not Open-H-Hospital policy. Correct them when you touch them.

This repo is the contributor-facing home: the contribution guide, the RFP, the validation script, the dataset README template, and agent skills. The conversion and synchronization scripts and the project page of Open-H-Embodiment were removed; hospital-specific converters do not exist yet.

## Repo Map

| Path | Purpose |
| :--- | :--- |
| `README.md` | Contribution guide: scope and tracks, LeRobot v3.0 install and format requirements, feature conventions, venue maps, synchronization and conversion guidance, validation. |
| `assets/Open-H-Hospital-RFP-v2.docx.pdf` | The current RFP (v2), verbatim. Authority for tracks, tiers, minimums and proposal requirements. DO NOT MODIFY OR REPLACE (see note below). |
| `assets/older/` | Superseded RFP versions (v1), for reference only. |
| `templates/dataset_template.md` | Dataset README template; contributors complete a copy as `meta/README.md` inside their dataset. |
| `scripts/validation/validate_dataset_submission.py` | Local compliance validator; the final check before a dataset is submitted. Includes the video-command lag check and the venue-model data tiers (see "Validation" below). |
| `scripts/validation/validate_formatting.py` | Deprecated name; a shim that runs `validate_dataset_submission.py` so old command lines keep working. |
| `environment.yml` | Pinned conda environment `open-h-hospital` (Python 3.12, `lerobot[dataset]==0.6.0`, `av`, `opencv-python-headless`, `pandas`, `pyarrow`) for the validator. |
| `ruff.toml` | Lint configuration for the scripts (`ruff check scripts/`). |
| `AGENTS.md` | This file: the operating guide for AI agents working in the repo. |
| `CLAUDE.md` | Pointer that directs Claude Code to this file. |
| `.claude/skills/submission-review/SKILL.md` | Skill: review a contributed dataset for compliance, metadata, kinematics, and hours. |
| `.claude/skills/dataset-conversion/SKILL.md` | Skill: help a contributor convert source data into LeRobot v3.0. |

## Tracks and Contribution Accounting

Participation is organized into two tracks (RFP Sections 1 and 4); a team may propose to either or both. Both are measured in HOURS of data (hours = `total_frames / fps / 3600`); trajectory counts are supplementary context only (the dataset template records both).

- **Track A, hospital robotics data**: synchronized recordings from robots working in a hospital setting (real or mock), of any type and purpose: delivery of medications, supplies and specimens, restocking, material handling, room turnover, patient transport and bedside support, cleaning and disinfection, mobile radiology. Required: time-aligned camera streams and robot kinematics, in the LeRobot format, with calibration data and a robot description (USD, URDF, DH parameters or equivalent). Optional: tactile and non-visual data. Encouraged: time-aligned narration, camera intrinsics, demonstration-quality labels and success / recovery / failure flags per episode. This repo's scripts, template and skills are Track A tooling.
- **Track B, hospital workflow data**: annotated video of the flow of patients, staff, equipment or supplies in or around a hospital: exocentric (security, tripod or third-party cameras) or egocentric (worn by staff), RGB or RGB-D. It must come with time-aligned narration or description of the sub-task (audio or text). Optionally with structured data on hospital or department performance (length of stay, procedure duration, outcomes).

## Collection-Tier Vocabulary

Track A: **real world** (actual hospital operations), **staged** (physical robots in a laboratory or mock hospital), **simulation** (virtual hospital environments). Track B: **clinical** (working hospital hours, with IRB or ethics oversight), **staged**, **simulation**. The minimum hours per tier are in the RFP tables (Track A under the heading numbered 4.3, Track B under 4.2). READ the numbers from the RFP at need, never duplicate its tables (they would go stale). The RFP is a PDF; extract its text first (see "Reading the RFP" below).

Known defects of the RFP text (v2), mostly inherited from the Open-H-Embodiment RFP (do not repeat them, and do not edit the PDF): one sentence gives the preference order "clinical, in-vivo, ex-vivo, phantom or table-top, simulation" and speaks of relative weights, but the tier tables that follow are what applies; the section numbers run 4.1, 4.3, 4.2, 4.5; the stream list mentions ultrasound and surgical video; the proposal requirements speak of annotation types and labels per type for Track B; and the timeline gives the proposal deadline as "Jan 31, 2026", which should read 2027 (as announced in `README.md`, "Updates"). The submission form is linked in the RFP and in `README.md`; the different short links all lead to the same form.

## Kinematics Policy

- Robots with a manipulator: native Cartesian end-effector kinematics are REQUIRED (RFP); joint-space kinematics are optional and auxiliary.
- Mobile bases without a manipulator (AMRs, delivery robots, robot dogs) have no end effector. For them the kinematics are the commanded base velocity in `action`, the measured base pose in `observation.pose` and the measured base velocity (layout below). This is the convention of this repo and of the validator; the RFP text does not spell it out.
- Mobile manipulators and humanoids provide both.
- Video-only datasets with inferred poses that demonstrate a high level of accuracy are considered case-by-case; flag them for steering review, do not reject them outright.
- Track B video must come with time-aligned narration or sub-task description; video without it does not qualify.

## Feature-Naming Conventions

Keep these names identical across the README, template, skills, and validator whenever editing any of them.

- Required features (validator ERROR when missing): `action` and `observation.state`. `action` is the command as issued, `observation.state` what was measured; they must not be copies of each other. Name every dimension.
- Manipulators: both hold absolute Cartesian end-effector kinematics laid out `[x_m, y_m, z_m, qx, qy, qz, qw, gripper]` per arm; multi-arm platforms concatenate one block per arm, with the arm order documented in the feature names. Actions are positional setpoints (target poses and gripper angles), not velocities.
- Mobile bases: `action` is the commanded base velocity, with names the validator recognises as velocities (for example `cmd_forward`, `cmd_lateral`, `cmd_yaw`, or `vx`, `vy`, `wz`). `observation.pose` is the measured base (or sensor) pose in the map frame, `[x, y, z, qx, qy, qz, qw]`. Recommended per-frame fields: `observation.meta.base_velocity` (measured), `observation.meta.executed_action` (command after safety layers), `observation.meta.imu`, `observation.meta.safety_event`.
- Control source per frame (manual / autonomous / overridden): `observation.meta.action_source`. A WARNING when missing.
- Joint-space kinematics (optional): `observation.meta.joint_positions`. Auxiliary streams live under `observation.meta.<field>` and are never concatenated into `observation.state`.
- Camera streams: `observation.images.<view>` (examples: `observation.images.front`, `observation.images.back`, `observation.images.wrist`, `observation.images.room`).
- Per-frame metadata: `observation.meta.<field>` (examples: `observation.meta.force_torque`, `observation.meta.attachment` for a towed cart or carried payload).
- Camera intrinsics: a file, `meta/calibration/camera_intrinsics.json`, keyed by camera feature name (`fx`/`fy`/`cx`/`cy`, resolution, distortion model and coefficients, including fisheye models). Mounting transforms: `meta/calibration/camera_extrinsics.json`. The clean split: static, dataset-level calibration lives in files under `meta/`; per-frame signals stay as `observation.meta.*` features. Write these files after `dataset.finalize()`. The validator also reads a rig layout (`meta/camera_calibration.json` with K / D, `meta/sensor_transforms.json`) and notes the Open-H location as INFO.
- Venue geometry for mobile robots: inside the dataset root under `meta/maps/` and `meta/lidar_scans/` (README "Venue Maps").
- Anonymization: per-frame masks under `meta/anonymization/`, or blur regions as features (boxes are accepted with an INFO line).
- Timestep-level language: `instruction.text`.
- Ground-truth capture clocks: `observation.meta.host_stamp_ns` for the reference (video) stream, plus `observation.meta.<stream>_stamp_ns` (e.g., `observation.meta.kinematics_stamp_ns`) for each additional stream captured at its own rate and resampled onto the frame timeline (all int64, Unix-epoch nanoseconds, one per frame). LeRobot's canonical `timestamp` column is always the frame timeline (`frame_index / fps`; the library does not accept explicit per-frame timestamps), so raw hardware stamps are preserved losslessly in these pass-through features. Streams must be captured or resampled at a fixed rate; when resampling to the frame timeline, choose the method by field type: linear interpolation for continuous or positional fields, spherical linear interpolation (Slerp) for quaternion orientation, and zeroth-order hold for categorical or slowly-changing metadata.
- Quality bars (suggested): >= 15 Hz minimum (a warning below it), >= 20 Hz recommended, >= 480p, MP4 video encoding, synchronization tolerance recorded via `tolerance_s` (typical 0.1 s).

## Validation

`scripts/validation/validate_dataset_submission.py <dataset> [-v] [--lag-json out.json]` runs locally (Python 3.12, `lerobot[dataset]==0.6.0`, plus `av`, `opencv-python`, `pandas`, `pyarrow`). It prints ERROR (must fix), WARNING (should fix), INFO and SUCCESS lines and exits 1 if any ERROR remains. Checks, in run order:

- LeRobot v3.0 structure and metadata files (`info.json`, `stats.json`, `tasks.parquet`, `episodes/`: ERROR when missing, LeRobot cannot load the dataset without them), `meta/README.md` (ERROR when missing), `info.json` (fps: WARNING below 15 Hz, INFO from 15 up to 20 Hz; splits: missing `val` / `test` is INFO, `recovery` / `failure` suggested; features, resolution), videos, episodes, the `timestamp` column, synchronization documentation.
- Capture clocks: `observation.meta.host_stamp_ns` present; every `*_stamp_ns` column only increases, no gaps above 2.5 frames, each stream within one frame of the reference stream, repeated-frame flags below 0.1 %.
- Calibration: `meta/calibration/camera_intrinsics.json` (or the rig layout `meta/camera_calibration.json`) complete and plausible per camera (size, principal point, coefficient count for the named distortion model, incl. fisheye), extrinsics, robot description (URDF / USD / DH) under `meta/`.
- State and action: per-dimension names, `action` not a copy of `observation.state`, NaN / Inf, unit quaternions, per-frame control source `observation.meta.action_source`; for velocity-commanded mobile bases also the recommended `observation.meta.*` fields, a command-coverage histogram and agreement of commanded and measured velocity. The validator does not check that a manipulator's `action` follows the Cartesian layout: verify that in review.
- Venue-model data tiers (`meta/maps/<segment>/map_3d.*` required, 2D map, raw scans, segments, timing and more recommended; only inside the root: folders beside it do not count and are named in the "Missing" line as a hint; README "Venue Maps"), plus pose quality (finite, unit quaternions, robot actually moved). Warnings only.
- Anonymization masks (`meta/anonymization/`), episode lengths, `instruction.text`, collection tier (real world / staged / simulation) and leftover template placeholders in `meta/README.md`.
- **Video-command lag** (below), then loading through LeRobot.

### Video-command lag check

What it finds: rows whose video frame and commands come from different times. A regular `timestamp` column does not rule this out: a released teleoperation set had the video 0.53 s ahead of the commands (drifting from 0.68 s ahead to 0.30 s behind across episodes) and passed every timestamp check. A world model trained on it reacted weakly to the commands.

How: per segment, cross-correlate the command motion (summed row-to-row displacement of each Cartesian position triplet in `action`, e.g. `x_left/y_left/z_left` or `x_m/y_m/z_m`; zero while a clutch is pressed or an arm is not engaged) with the image motion (mean absolute difference of consecutive grey frames at 160x90), both high-passed over 1 s, over shifts of ±1.2 s. Lag > 0 means the image follows the commands. Long recordings, and datasets of fewer than 3 episodes, are measured in 60 s segments, sets of short episodes on each episode's first 60 s. A segment needs at least 15 s of active control and 7.2 s of length; readings with correlation below 0.2 are weak. Where `action` has a gripper command on a 0–1 scale (names with `gripper`, `jaw`), the image response around clean jaw onsets is also timed (≥ 50 events per kind).

Rules (defaults): median lag pass −0.100 to +0.100 s, warn to ±0.133 s, else ERROR; spread ≤ 0.035 s pass, ≤ 0.05 s warn, measured as the inter-quartile range / 1.349 (equals the sd for normally spread readings; the plain sd is carried by a few far-off readings on scenes with weak correlation: a set in step read sd 0.36 s but spread 0.025 s, a set with a varying offset 0.24 s in both); drift between the medians of the first and last third (at least 3 readings each) ≤ 0.035 s pass, ≤ 0.05 s warn; long recordings also fail on any clear segment outside −0.150 to +0.167 s; short episodes are never failed singly (jumps > 0.1 s between neighbours are reported). Jaw response peak +0.083 to +0.250 s pass, at or before +0.05 s ERROR; a bootstrap interval wider than 0.1 s, or a maximum on the edge of the ±0.5 s window, means no clean peak and is not judged. The jaw onset is the last flat command row before the jaw moves (synthetic data with a known +0.100 s response reads +0.100 s). The position signal uses only x/y/z position triplets (`quat_x`, `force_x`, `thumbstick_x` and the like are skipped). Under 3 readings or under half of the segments measurable (too-short tail pieces not counted): INCONCLUSIVE (WARNING), never a pass. The method reads about 0.1 s below hand-timed events, so its numbers are only comparable with readings of the same method. Known readings of 60 Hz teleoperation recordings in step: −0.067 to +0.067 s (pass); the defective set: −0.533 s (fails).

Velocity commands (mobile bases) and other action layouts are measured but not judged against these bands, which come from hand-controller positions; only video clearly ahead of the commands is reported, as a WARNING. Do not tune the measurement parameters (frame size, filter, search range): the reference values hold only for them. Change the bands instead (`--lag-median-pass`, `--lag-median-warn`, `--lag-segment-band`) when a system has a different, verified delay. Options: `--skip-sync-check`, `--skip-jaw-check`, `--lag-camera`, `--lag-max-segments`, `--jaw-max-events`, `--lag-json`.

## Common Workflows

### Review a submission

Use the `submission-review` skill (`.claude/skills/submission-review/SKILL.md`). In short: run `scripts/validation/validate_dataset_submission.py` on the dataset, check every required metadata item against the RFP, verify the kinematics in `action` / `observation.state` (Cartesian end-effector for manipulators, base velocity and pose for mobile bases), compute hours of synchronized data, and produce a structured review with a verdict and concrete fixes. Treat a failed or INCONCLUSIVE video-command lag as a finding of its own: ask for the pairing to be fixed or verified (e.g. by stepping through a few command events frame by frame), never pass it on timestamps alone.

### Help a contributor convert data

Use the `dataset-conversion` skill (`.claude/skills/dataset-conversion/SKILL.md`). In short: identify the source layout (HDF5, Zarr, ROS bags, CSV plus frames), establish synchronization, map streams to the feature-naming conventions above, write a converter with the LeRobot library (the repo ships none), then run the validator and iterate until it passes clean.

## The RFP Is Read-Only

`assets/Open-H-Hospital-RFP-v2.docx.pdf` is the verbatim RFP (v2; the superseded v1 is in `assets/older/`) and the authority for tracks, tier minimums, the timeline and proposal requirements. Agents must not modify, replace, or re-export it, even to fix the defects listed under "Collection-Tier Vocabulary": report them to the maintainers instead. If other documents need numbers that live in the RFP, link to the RFP and do not copy them.

### Reading the RFP

The RFP is a PDF; extract its text before quoting or comparing numbers:

```bash
pdftotext assets/Open-H-Hospital-RFP-v2.docx.pdf -        # if poppler is installed
```

or, without poppler:

```bash
pip install pypdf
python -c "import pypdf; print('\n'.join(p.extract_text() for p in pypdf.PdfReader('assets/Open-H-Hospital-RFP-v2.docx.pdf').pages))"
```
