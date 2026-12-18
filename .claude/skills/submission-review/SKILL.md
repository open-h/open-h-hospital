---
name: submission-review
description: Review an Open-H-Hospital dataset submission for format compliance, required metadata, kinematics (Cartesian end-effector for manipulators, base velocity and pose for mobile bases), and hours accounting. Use when asked to review, validate, or grade a contributed dataset.
---

# Submission Review

Review a contributed dataset against the Open-H-Hospital requirements. Submissions are LeRobot format v3.0 datasets (the guide pins the `lerobot[dataset]==0.6.0` package; any lerobot >= 0.4.0 can read format v3.0, and the package version and the dataset format version are separate versioning schemes). Contributions are measured in hours of synchronized data against the per-tier minimums in the RFP; trajectory counts are supplementary context only.

## Procedure

### 1. Run the validator

```bash
python scripts/validation/validate_dataset_submission.py <dataset_path> --verbose
```

`<dataset_path>` is a dataset root: the folder that contains `meta/`, `data/` and `videos/`. A delivery may hold many roots (for example one per session, `session=<id>/lerobot_dataset_final_v3`); validate each one and aggregate the counts and the distinct messages. The video-command lag check decodes video: run it on a compute node, not a login node.

Capture the full report. Every ERROR must be resolved before acceptance; WARNINGs become fix items in the review. Classify each one as a real data problem, a layout difference (the data exists but not where the validator looks, for example maps beside the root; they must move inside it) or a validator false alarm.

### 2. Verify the LeRobot v3.0 layout and the dataset README

Expected layout:

- `meta/info.json` with `"codebase_version": "v3.0"`
- `meta/stats.json`
- `meta/tasks.parquet`
- `meta/episodes/chunk-*/file-*.parquet`
- `data/chunk-*/file-*.parquet` (each parquet aggregates MULTIPLE episodes)
- `videos/<camera_key>/chunk-*/file-*.mp4`

If you see `meta/episodes.jsonl`, `meta/episodes_stats.jsonl`, `meta/tasks.jsonl`, or `data/chunk-*/episode_*.parquet`, the dataset is still v2.1: the contributor must convert with the official script (module `lerobot.scripts.convert_dataset_v21_to_v30` in lerobot 0.6.0; for local-only datasets add `--root <dataset_dir> --push-to-hub false`, where `--root` is the dataset directory itself).

Confirm `meta/README.md` exists and is a completed copy of `templates/dataset_template.md`: no unfilled `[...]` placeholders, and the synchronization section documents the method and sample rates.

### 3. Check required metadata

Every submission must state, in `meta/README.md` and the dataset metadata:

- Track and domain (for example logistics and delivery, restocking and material handling, nursing support, cleaning and disinfection, mobile radiology) and the demonstrated tasks or skills.
- Robotic platform(s).
- Collection tier: real world, staged, or simulation (Track A); clinical, staged, or simulation (Track B).
- For mobile robots: sites, areas and floors covered, crowd level, towed or carried equipment, and the coordinate frames of poses and maps.
- Modalities present, with synchronization method and sample rates.
- Licence (OpenMDW-1.1) and de-identification status (HIPAA Safe Harbor or equivalent, GDPR for European contributors, including scrubbing imaging and video metadata on export).
- Where a robot is involved: calibration data and robot CAD / kinematic-tree descriptions (USD, URDF, DH parameters, or equivalent). Hand-eye calibration is not required.
- Camera intrinsics (encouraged for calibrated optical cameras): a `meta/calibration/camera_intrinsics.json` file keyed by camera feature name. Note its absence as a fix item, not a hard blocker.
- Encouraged (note their absence, do not fail on it): time-aligned narration or sub-task descriptions, correlated anonymized patient information, demonstration-quality labels (expert, intermediate, novice), and task-success labels (success, recovery, failure).

### 4. Verify the kinematics

Inspect the `features` in `meta/info.json` and sample the data. The validator checks names, NaN, unit quaternions and that `action` is not a copy of the state, but not the layout:

- Manipulators: `action` and `observation.state` must hold absolute Cartesian end-effector kinematics laid out `[x_m, y_m, z_m, qx, qy, qz, qw, gripper]` per arm; multi-arm platforms concatenate one block per arm. `action` is the commanded positional setpoint (target pose and gripper angle), not a velocity; `observation.state` is the measured pose.
- Mobile bases without a manipulator: `action` is the commanded base velocity (for example `cmd_forward`, `cmd_lateral`, `cmd_yaw`), the measured pose is `observation.pose` (`[x, y, z, qx, qy, qz, qw]` in the map frame) and the measured velocity `observation.meta.base_velocity`. Check the validator's command coverage (idle share, rare manoeuvres), the agreement of commanded and measured velocity, the share of frames without a pose, and whether the robot moved at all. For venue-model use, check the venue-model coverage line and that maps and scans are inside the root under `meta/maps/` and `meta/lidar_scans/`.
- Mobile manipulators and humanoids: both.
- Sanity-check values: positions in plausible meters, quaternions near unit norm, signals varying over time. An `observation.state` filled with zeros or a constant is not real kinematics.
- Joint-space kinematics, if present, belong at `observation.meta.joint_positions` (auxiliary), never concatenated into `observation.state`.
- Video-only submissions with inferred poses are considered case-by-case: verify the claimed pose accuracy and derivation method are documented in `meta/README.md`, and flag the submission for steering review instead of a hard pass/fail.

### 5. Compute hours and compare against minimums

Hours = `total_frames / fps / 3600`, both read from `meta/info.json`. Cross-check against the total hours stated in `meta/README.md`. Compare against the per-tier hour minimums in the RFP (`assets/Open-H-Hospital-RFP-v2.docx.pdf`; Track A under the heading numbered 4.3, Track B under 4.2); read them from the RFP at review time, never from memory, and never copy the RFP tables into other documents. The RFP is a PDF, so extract its text first (see "Reading the RFP" in `AGENTS.md`). Report hours as the measure of contribution; a trajectory count may be included as supplementary context only.

### 6. Confirm this is not raw unlabeled video

A Track A dataset that contains only `observation.images.*` streams with no state, action, or pose signals does not qualify, unless it is a documented inferred-pose case (step 4) flagged for steering review. Track B video must come with time-aligned narration or description of the sub-task. Every episode needs task text stating the task and target (in the per-episode task and `instruction.text` where present), never a generic label.

### 7. Produce the review

Verdict is one of: **accept**, **accept-with-fixes**, **needs-work**.

- accept: validator clean, all metadata present, kinematics and hours verified.
- accept-with-fixes: no structural blockers, but specific items must be corrected (list them with exact instructions).
- needs-work: validator errors, missing required metadata, missing or fake kinematics, raw unlabeled video, or hours below the applicable minimum.

## Reporting format

```markdown
# Submission Review: <dataset name>

- Dataset path: <path>
- Reviewed: <date>
- Verdict: accept | accept-with-fixes | needs-work

## Summary
- Hours (computed): <X.X> h  (claimed: <Y.Y> h)
- Collection tier: <tier>; RFP minimum for this tier: see assets/Open-H-Hospital-RFP-v2.docx.pdf
- Kinematics (Cartesian EE / base velocity + pose): verified | not verified | inferred-pose (steering review)
- Validator: <E> errors, <W> warnings

## Findings
| # | Check | Status | Details | Required fix |
|---|-------|--------|---------|--------------|
| 1 | Validator | pass/fail | ... | ... |
| 2 | v3.0 layout + meta/README.md | pass/fail | ... | ... |
| 3 | Required metadata | pass/fail | ... | ... |
| 4 | Kinematics | pass/fail | ... | ... |
| 5 | Hours vs minimum | pass/fail | ... | ... |
| 6 | Not raw unlabeled video | pass/fail | ... | ... |

## Fix instructions
1. <concrete, ordered steps the contributor should take>
```

Style notes for the review text: initiative names hyphenated (Open-H-Hospital); hours, not trajectory or episode counts, as the measure of contribution. Technical questions: the contacts in Section 9 of the RFP.
