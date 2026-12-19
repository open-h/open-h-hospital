#!/usr/bin/env python
"""
Open-H Dataset Validation Script

This script validates LeRobot datasets for compliance with:
1. LeRobot dataset format v3.0 specifications
2. Open-H data collection initiative requirements and recommendations

This is a LOCAL validation tool designed to be run as a final check before
uploading your dataset to HuggingFace or other platforms. It does NOT require
internet access or authentication.

Usage:
    python scripts/validation/validate_dataset_submission.py /path/to/lerobot/dataset

    For verbose output:
    python scripts/validation/validate_dataset_submission.py /path/to/dataset --verbose

The script performs comprehensive checks on:
- Dataset structure and format compliance
- Required features and naming conventions
- Per-frame metadata (observation.meta.*)
- Data quality metrics (fps, resolution, synchronization)
- Recovery/failure example handling
- Capture clocks (host_stamp_ns and per-stream stamps: monotonic, gaps,
  offsets between streams, repeated frames)
- Calibration (camera intrinsics and extrinsics, robot description)
- State and action (names, commanded vs measured, quaternions, control source,
  mobile-base fields, command coverage)
- Anonymization masks, episode structure, README template leftovers
- Video-command lag: decodes the video and measures the offset between image
  motion and command motion. This finds frames stored with commands from a
  different time, which a regular timestamp column does not reveal.
  Skip with --skip-sync-check.
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

# Suppress FFmpeg/AV1 warnings
os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
os.environ["FFMPEG_HIDE_BANNER"] = "1"

from importlib.metadata import version as get_version

import cv2
from lerobot.datasets.lerobot_dataset import LeRobotDataset

REQUIRED_LEROBOT_VERSION = "0.6.0"
_installed_version = get_version("lerobot")
if _installed_version != REQUIRED_LEROBOT_VERSION:
    raise ImportError(
        f"lerobot version mismatch: installed {_installed_version}, "
        f"expected {REQUIRED_LEROBOT_VERSION}. "
        f"Install with: pip install lerobot=={REQUIRED_LEROBOT_VERSION}"
    )

class ValidationLevel(Enum):
    """Validation severity levels"""

    ERROR = "ERROR"  # Must fix for compliance
    WARNING = "WARNING"  # Should fix for best practices
    INFO = "INFO"  # Suggestions for improvement
    SUCCESS = "SUCCESS"  # Validation passed


@dataclass
class ValidationResult:
    """Container for validation results"""

    level: ValidationLevel
    category: str
    message: str
    details: Optional[str] = None


@dataclass
class ValidationReport:
    """Complete validation report"""

    results: List[ValidationResult] = field(default_factory=list)
    dataset_path: Optional[Path] = None

    @property
    def error_count(self) -> int:
        return sum(1 for r in self.results if r.level == ValidationLevel.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.results if r.level == ValidationLevel.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for r in self.results if r.level == ValidationLevel.INFO)

    @property
    def success_count(self) -> int:
        return sum(1 for r in self.results if r.level == ValidationLevel.SUCCESS)

    @property
    def is_compliant(self) -> bool:
        return self.error_count == 0


# ---------------------------------------------------------------------------
# Video-command lag detection
#
# Detects a time offset between the stored video frames and the stored
# commands (`action`) of the same rows. Such an offset passes every check of
# the `timestamp` column: it was found in a released dataset whose timestamps
# were regular. The reference values (bands below) were measured with exactly
# this procedure on 60 Hz teleoperation recordings, so the parameters below
# must not be changed.
#
# Sign convention: lag = time by which the image's motion follows the
# commands' motion. Positive = image changes after the command (expected
# physical delay). Negative = video ahead of the commands (cannot be real).
# ---------------------------------------------------------------------------

LAG_MAX_S = 1.2  # search range of the cross-correlation, seconds
LAG_FRAME_SIZE = (160, 90)  # grey frames for the image-motion signal
LAG_SEGMENT_S = 60.0  # segment length for long recordings
LAG_MIN_ACTIVE_S = 15.0  # minimum active control per segment
LAG_MIN_SEGMENT_FACTOR = 6  # minimum segment length = 6 x LAG_MAX_S
LAG_MIN_CORR = 0.2  # below this the reading is weak

JAW_FRAME_SIZE = (320, 180)
JAW_FLAT_S, JAW_FLAT_RANGE = 0.3, 0.03
JAW_STEP_S, JAW_STEP_MIN = 0.1, 0.25
JAW_REFRACTORY_S = 0.8
JAW_CLEAN_BEFORE_S, JAW_CLEAN_AFTER_S = 0.4, 0.8
JAW_CLIP_BEFORE_S, JAW_CLIP_AFTER_S = 1.2, 1.0
JAW_TOP_PIXELS = 0.02
JAW_PEAK_WINDOW_S = 0.5
JAW_BOOTSTRAP = 300
JAW_MIN_EVENTS = 50
JAW_MAX_INTERVAL = 0.1  # wider 95 % interval = no clean peak (clean readings were 0.02-0.05 s wide)

# Default pass / warn bands. The method reads about 0.1 s below hand-timed
# events, so data in step can read slightly negative. The defaults span
# recordings known to be in step and to train well (medians between -0.067 s
# and +0.067 s) and still fail the defect this check exists for (median
# -0.53 s, spread 0.24 s). A dataset only slightly ahead is caught by the jaw
# response instead.
# Systems with another known delay can set their own band
# (--lag-median-pass, --lag-median-warn, --lag-segment-band).
LAG_MEDIAN_PASS = (-0.100, 0.100)
LAG_MEDIAN_WARN = (-0.133, 0.133)
LAG_SEGMENT_BAND = (-0.150, 0.167)
LAG_SD_PASS, LAG_SD_WARN = 0.035, 0.05
LAG_DRIFT_PASS, LAG_DRIFT_WARN = 0.035, 0.05
JAW_PASS = (0.083, 0.250)
JAW_FAIL_AT_OR_BEFORE = 0.05

GRIPPER_TOKENS = ("gripper", "jaw")
# Name tokens that mark x/y/z triplets which are not Cartesian positions
NON_POSITION_TOKENS = {
    "q", "quat", "quaternion", "rot", "rotation", "orient", "orientation", "ori", "euler", "rpy",
    "ang", "angle", "angular", "axis", "vel", "velocity", "acc", "accel", "acceleration",
    "force", "torque", "wrench", "tau", "thumbstick", "joystick",
}
VELOCITY_NAME_RE = (
    r"(^|_)(vx|vy|vz|wx|wy|wz|v_x|v_y|w_z|linear_x|linear_y|angular_z|"
    r"cmd_forward|cmd_lateral|cmd_yaw|forward|lateral|yaw_rate)(_|$)"
)


def _feature_names(feature: Optional[Dict]) -> List[str]:
    """Flat list of per-dimension names of a feature in info.json, or []."""
    if not isinstance(feature, dict):
        return []
    names = feature.get("names")
    if isinstance(names, dict):  # e.g. {"motors": [...]} or {"axes": [...]}
        for value in names.values():
            if isinstance(value, list):
                return [str(n) for n in value]
        return []
    if isinstance(names, list) and all(isinstance(n, str) for n in names):
        return list(names)
    return []


def _position_triplets(names: List[str]) -> List[tuple]:
    """Column triplets (x, y, z) of Cartesian positions.

    Matches names whose underscore-separated tokens differ only in x/y/z:
    `x_left`/`y_left`/`z_left` (two hand controllers), `x_m`/`y_m`/`z_m`
    (Open-H convention), `psm1_x_m`, ... Names with a token of orientation,
    velocity, force or input devices (`quat_x_left`, `force_x`, `thumbstick_x`)
    are not positions and are skipped.
    """
    index = {name: i for i, name in enumerate(names)}
    triplets = []
    for name in names:
        tokens = name.split("_")
        if any(t.lower() in NON_POSITION_TOKENS for t in tokens):
            continue
        for t, token in enumerate(tokens):
            if token not in ("x", "X"):
                continue
            others = []
            for axis in ("y", "z"):
                swapped = list(tokens)
                swapped[t] = axis if token == "x" else axis.upper()
                others.append("_".join(swapped))
            if all(o in index for o in others):
                triplets.append((index[name], index[others[0]], index[others[1]]))
    return triplets


def _command_signal(action: np.ndarray, names: List[str]) -> tuple:
    """Per-row command-motion signal and the method used.

    - "position": summed norm of the row-to-row displacement of every Cartesian
      position triplet in `action` (the hand-motion signal; reference
      values exist only for this method).
    - "velocity": summed magnitude of the velocity commands (mobile bases),
      each dimension divided by its standard deviation. No reference band yet.
    - "generic": norm of the row-to-row change of the standardised action
      vector. No reference band yet.
    """
    import re

    triplets = _position_triplets(names) if names else []
    if triplets:
        total = np.zeros(len(action))
        for triplet in triplets:
            position = action[:, list(triplet)]
            total += np.linalg.norm(
                np.diff(position, axis=0, prepend=position[:1]), axis=1
            )
        return total, "position"
    velocity = [i for i, n in enumerate(names) if re.search(VELOCITY_NAME_RE, n.lower())]
    if velocity:
        v = action[:, velocity]
        return (np.abs(v) / (v.std(axis=0) + 1e-12)).sum(axis=1), "velocity"
    a = (action - action.mean(axis=0)) / (action.std(axis=0) + 1e-12)
    return np.linalg.norm(np.diff(a, axis=0, prepend=a[:1]), axis=1), "generic"


def _idle_rows(
    action: np.ndarray,
    state: Optional[np.ndarray],
    action_names: List[str],
    state_names: List[str],
) -> tuple:
    """Rows without control: a clutch pressed or an arm not engaged.

    Clutch columns: names in `action` containing "clutch" (> 0.5 = pressed).
    Engagement: names in `observation.state` containing "engaged" (not all 1 =
    idle).
    Returns (idle mask, whether any such flag exists).
    """
    idle = np.zeros(len(action), dtype=bool)
    clutch = [i for i, n in enumerate(action_names) if "clutch" in n.lower()]
    engaged = []
    if clutch:
        idle |= (action[:, clutch] > 0.5).any(axis=1)
    if state is not None and state.ndim == 2:
        engaged = [i for i, n in enumerate(state_names) if "engaged" in n.lower()]
        if engaged:
            idle |= ~(state[:, engaged] == 1).all(axis=1)
    return idle, bool(clutch or engaged)


def _highpass(signal: np.ndarray, width: int) -> np.ndarray:
    return signal - np.convolve(signal, np.ones(width) / width, mode="same")


def _lag_of(command: np.ndarray, motion: np.ndarray, fps: float) -> Dict:
    """Shift of the image motion against the command motion."""
    a, b = _highpass(command, round(fps)), _highpass(motion, round(fps))
    a, b = a / (a.std() + 1e-12), b / (b.std() + 1e-12)
    span, count = round(LAG_MAX_S * fps), len(a)
    lags = np.arange(-span, span + 1)
    corr = np.array(
        [np.mean(a[span : count - span] * b[span + k : count - span + k]) for k in lags]
    )
    k = int(np.argmax(corr))
    return {"lag": float(lags[k] / fps), "corr": float(corr[k])}


def _grey_frames(path: str, start: float, count: int, fps: float, size=LAG_FRAME_SIZE):
    """`count` consecutive grey frames from `start` seconds in a video file."""
    import av

    done = 0
    with av.open(path) as container:
        stream = container.streams.video[0]
        origin = stream.start_time or 0
        container.seek(
            origin + int(max(0.0, start - 1.0) / stream.time_base), stream=stream
        )
        for frame in container.decode(stream):
            if float((frame.pts - origin) * stream.time_base) < start - 0.5 / fps:
                continue
            yield frame.reformat(
                width=size[0], height=size[1], format="gray"
            ).to_ndarray().astype(np.float32)
            done += 1
            if done == count:
                return
    raise ValueError(f"{path}: decoded {done} of {count} frames from {start:.3f} s")


def _image_motion(path: str, start: float, count: int, fps: float) -> np.ndarray:
    """Mean absolute difference of consecutive grey frames; the first value is 0."""
    motion, previous = np.zeros(count), None
    for index, frame in enumerate(_grey_frames(path, start, count, fps)):
        if previous is not None:
            motion[index] = np.abs(frame - previous).mean()
        previous = frame
    return motion


def _running_median(values: np.ndarray, width: int = 5) -> np.ndarray:
    half = width // 2
    return np.array(
        [np.median(values[max(0, i - half) : i + half + 1]) for i in range(len(values))]
    )


class OpenHDatasetValidator:
    """Validator for Open-H LeRobot datasets"""

    # Required LeRobot v3.0 structure
    REQUIRED_DIRS = ["videos", "meta"]
    REQUIRED_METADATA_FILES = [
        "info.json",
        "stats.json",
        "tasks.parquet",
    ]
    # v3.0 metadata directories containing chunked parquet files
    REQUIRED_METADATA_DIRS = ["episodes"]

    # Required features based on Open-H guidelines
    REQUIRED_FEATURES = ["action", "observation.state"]
    RECOMMENDED_IMAGE_PREFIX = "observation.images."

    # Open-H specific requirements
    MIN_FPS = 15  # Below this: WARNING. 15 Hz is acceptable (e.g. mobile-robot recordings at 15 FPS)
    RECOMMENDED_FPS = 20  # Below this (and at or above MIN_FPS): INFO only
    MIN_RESOLUTION = (480, 480)  # Minimum recommended resolution (height, width)

    # Per-frame metadata patterns
    HEALTHCARE_META_PATTERNS = [
        "observation.meta.tool",
        "observation.meta.force",
        "observation.meta.executed_action",
        "observation.meta.safety_event",
        "observation.meta.imu",
        "observation.meta.action_source",
        "observation.meta.base_velocity",
        "observation.meta.attachment",
        "instruction.text",
    ]

    # Recommended per-frame fields for mobile robots (data recommendations, section 3)
    MOBILE_RECOMMENDED_FEATURES = {
        "observation.meta.base_velocity": "measured base velocity",
        "observation.meta.executed_action": "command actually executed after safety layers",
        "observation.meta.imu": "IMU angular velocity and linear acceleration",
        "observation.meta.safety_event": "protective / emergency stops and collisions",
    }

    KNOWN_DISTORTION_MODELS = {
        "none": 0,
        "opencv_radtan": (4, 5, 8, 12, 14),
        "opencv_fisheye": 4,
        "kannala_brandt": 4,
        "equidistant": 4,
        "double_sphere": 2,
        "unified": 1,
    }

    def __init__(
        self,
        dataset_path: Path,
        verbose: bool = False,
        sync_options: Optional[Dict] = None,
    ):
        """
        Initialize validator with dataset path

        Args:
            dataset_path: Path to local dataset directory
            verbose: Enable verbose output
            sync_options: Settings of the video-command lag check (see main())
        """
        self.verbose = verbose
        self.report = ValidationReport()
        self.sync_options = {
            "enabled": True,
            "camera": None,
            "max_segments": 300,
            "median_pass": LAG_MEDIAN_PASS,
            "median_warn": LAG_MEDIAN_WARN,
            "segment_band": LAG_SEGMENT_BAND,
            "jaw": True,
            "jaw_max_events": 200,
            "json_out": None,
        }
        self.sync_options.update(sync_options or {})

        self.dataset_path = Path(dataset_path)
        self.report.dataset_path = self.dataset_path

        if not self.dataset_path.exists():
            raise ValueError(f"Dataset path does not exist: {self.dataset_path}")

        self._info_cache: Optional[Dict] = None
        self._episodes_cache = None
        self._frames_cache: Dict[str, object] = {}

    # ------------------------------------------------------------------
    # Shared loaders
    # ------------------------------------------------------------------

    def _info(self) -> Dict:
        """meta/info.json, or {} if missing or invalid."""
        if self._info_cache is None:
            try:
                with open(self.dataset_path / "meta" / "info.json", encoding="utf-8") as f:
                    self._info_cache = json.load(f)
            except (OSError, json.JSONDecodeError):
                self._info_cache = {}
        return self._info_cache

    def _fps(self) -> Optional[float]:
        try:
            fps = float(self._info().get("fps"))
            return fps if fps > 0 else None
        except (TypeError, ValueError):
            return None

    def _episodes(self):
        """Episode metadata (meta/episodes) as a DataFrame sorted by episode, or None."""
        if self._episodes_cache is None:
            import pandas as pd

            files = sorted((self.dataset_path / "meta" / "episodes").glob("chunk-*/file-*.parquet"))
            if not files:
                return None
            df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
            self._episodes_cache = df.sort_values("episode_index").reset_index(drop=True)
        return self._episodes_cache

    def _frames(self, columns: List[str]):
        """Data rows with the requested columns (those that exist), sorted by
        episode and frame index. Cached per column set."""
        import pandas as pd
        import pyarrow.parquet as pq

        key = ",".join(sorted(columns))
        if key in self._frames_cache:
            return self._frames_cache[key]
        files = sorted((self.dataset_path / "data").glob("chunk-*/file-*.parquet"))
        parts = []
        for f in files:
            available = set(pq.read_schema(f).names)
            wanted = [c for c in ["episode_index", "frame_index"] + columns if c in available]
            parts.append(pd.read_parquet(f, columns=list(dict.fromkeys(wanted))))
        df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
        if {"episode_index", "frame_index"} <= set(df.columns):
            df = df.sort_values(["episode_index", "frame_index"]).reset_index(drop=True)
        self._frames_cache[key] = df
        return df

    @staticmethod
    def _image_hw(feature_info: Dict) -> tuple:
        """(height, width) of an image feature; honours channels-first shapes."""
        shape = list(feature_info.get("shape", []))
        names = feature_info.get("names")
        if isinstance(names, list) and "height" in names and "width" in names and len(names) == len(shape):
            return shape[names.index("height")], shape[names.index("width")]
        if len(shape) == 3 and shape[0] in (1, 3, 4) and shape[2] not in (1, 3, 4):
            return shape[1], shape[2]
        return shape[0], shape[1]

    def _feature_alias(self, *candidates: str) -> Optional[str]:
        """First existing feature among the candidates (Open-H name first)."""
        features = self._info().get("features", {})
        return next((c for c in candidates if c in features), None)

    @staticmethod
    def _stack(series) -> np.ndarray:
        """Column of per-row vectors (or scalars) as a 2-D float array."""
        values = series.to_numpy()
        if len(values) and isinstance(values[0], (list, tuple, np.ndarray)):
            return np.stack([np.asarray(v, dtype=np.float64) for v in values])
        return np.asarray(values, dtype=np.float64).reshape(len(values), -1)

    def _video_features(self) -> List[str]:
        features = self._info().get("features", {})
        return [
            k
            for k, v in features.items()
            if k.startswith(self.RECOMMENDED_IMAGE_PREFIX)
            and isinstance(v, dict)
            and v.get("dtype") == "video"
        ]

    def _video_location(self, episode: Dict, video_key: str) -> Optional[tuple]:
        """(path, start seconds) of an episode's frames in its video file.

        LeRobot v3.0: several episodes can share a file; frame r of the episode
        is at `from_timestamp + r / fps`. LeRobot v2.1: one file per episode.
        """
        info = self._info()
        template = info.get("video_path")
        if not template:
            return None
        ep = int(episode["episode_index"])
        chunk_col = f"videos/{video_key}/chunk_index"
        if chunk_col in episode:
            path = template.format(
                video_key=video_key,
                chunk_index=int(episode[chunk_col]),
                file_index=int(episode[f"videos/{video_key}/file_index"]),
            )
            start = float(episode.get(f"videos/{video_key}/from_timestamp", 0.0) or 0.0)
        else:
            chunks_size = int(info.get("chunks_size", 1000) or 1000)
            path = template.format(
                episode_chunk=ep // chunks_size, video_key=video_key, episode_index=ep
            )
            start = 0.0
        full = self.dataset_path / path
        return (str(full), start) if full.exists() else None

    def add_result(
        self,
        level: ValidationLevel,
        category: str,
        message: str,
        details: Optional[str] = None,
    ):
        """Add a validation result to the report"""
        result = ValidationResult(level, category, message, details)
        self.report.results.append(result)

        if self.verbose or level in [ValidationLevel.ERROR, ValidationLevel.WARNING]:
            self._print_result(result)

    def _print_result(self, result: ValidationResult):
        """Print a validation result with formatting"""
        symbols = {
            ValidationLevel.ERROR: "❌",
            ValidationLevel.WARNING: "⚠️",
            ValidationLevel.INFO: "ℹ️",
            ValidationLevel.SUCCESS: "✅",
        }
        colors = {
            ValidationLevel.ERROR: "\033[91m",
            ValidationLevel.WARNING: "\033[93m",
            ValidationLevel.INFO: "\033[94m",
            ValidationLevel.SUCCESS: "\033[92m",
        }
        reset = "\033[0m"

        symbol = symbols[result.level]
        color = colors[result.level]

        print(
            f"{color}{symbol} [{result.level.value}] {result.category}: {result.message}{reset}"
        )
        if result.details and self.verbose:
            print(f"    Details: {result.details}")

    def validate_directory_structure(self):
        """Validate LeRobot v3.0 directory structure"""
        category = "Directory Structure"

        # Check required directories
        for dir_name in self.REQUIRED_DIRS:
            dir_path = self.dataset_path / dir_name
            if not dir_path.exists():
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Required directory '{dir_name}' not found",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Required directory '{dir_name}' exists",
                )

        # Check for data directory with parquet chunks
        data_dir = self.dataset_path / "data"
        if not data_dir.exists():
            self.add_result(
                ValidationLevel.ERROR, category, "Required directory 'data' not found"
            )
        else:
            # Look for chunk directories
            chunk_dirs = list(data_dir.glob("chunk-*"))
            if not chunk_dirs:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    "No chunk directories found in data/ (expected format: data/chunk-000/)",
                )
            else:
                # Check for parquet files in chunks
                parquet_files = []
                for chunk_dir in chunk_dirs:
                    parquet_files.extend(list(chunk_dir.glob("file-*.parquet")))
                if not parquet_files:
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        "No data parquet files found in chunk directories (expected format: file-000.parquet)",
                    )
                else:
                    self.add_result(
                        ValidationLevel.SUCCESS,
                        category,
                        f"Found {len(parquet_files)} data parquet files in {len(chunk_dirs)} chunk(s)",
                    )

    def validate_metadata_files(self):
        """Validate required metadata files"""
        category = "Metadata Files"
        metadata_dir = self.dataset_path / "meta"

        if not metadata_dir.exists():
            self.add_result(
                ValidationLevel.ERROR, category, "Metadata directory not found"
            )
            return

        # Check required metadata files
        for file_name in self.REQUIRED_METADATA_FILES:
            file_path = metadata_dir / file_name
            if not file_path.exists():
                if file_name in ("stats.json", "tasks.parquet"):
                    # Not an Open-H rule: LeRobot cannot load a dataset without these files
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"'{file_name}' not found: the dataset cannot be loaded by LeRobot v3.0 without it",
                        "Written by the LeRobot tooling when the dataset is finalized (dataset.finalize()); "
                        "re-run the conversion's final step or regenerate it from the data",
                    )
                    continue
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Required metadata file '{file_name}' not found",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Metadata file '{file_name}' exists",
                )

        # Check required metadata directories (chunked parquet files in v3.0)
        for dir_name in self.REQUIRED_METADATA_DIRS:
            dir_path = metadata_dir / dir_name
            if not dir_path.is_dir():
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Required metadata directory '{dir_name}' not found",
                )
            elif not list(dir_path.glob("chunk-*/file-*.parquet")):
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"No parquet files found in 'meta/{dir_name}' "
                    "(expected format: meta/episodes/chunk-000/file-000.parquet)",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Metadata directory '{dir_name}' exists",
                )

        # Check for Open-H required README.md
        readme_path = metadata_dir / "README.md"
        if not readme_path.exists():
            self.add_result(
                ValidationLevel.ERROR,
                category,
                "README.md not found in metadata directory (Open-H requirement)",
                "Create README.md using the provided template",
            )
        else:
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                "README.md found in metadata directory",
            )


    def validate_info_json(self):
        """Validate info.json content and Open-H requirements"""
        category = "Dataset Info"
        info_path = self.dataset_path / "meta" / "info.json"

        if not info_path.exists():
            return

        try:
            with open(info_path, "r", encoding="utf-8") as f:
                info = json.load(f)
        except json.JSONDecodeError as e:
            self.add_result(
                ValidationLevel.ERROR, category, f"Invalid JSON in info.json: {e}"
            )
            return

        # Check FPS
        if "fps" in info:
            fps = info["fps"]
            if fps < self.MIN_FPS - 0.01:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    f"FPS ({fps}) below the minimum ({self.MIN_FPS} Hz)",
                    f"Collect at >= {self.MIN_FPS} Hz, ideally >= {self.RECOMMENDED_FPS} Hz",
                )
            elif fps < self.RECOMMENDED_FPS:
                self.add_result(
                    ValidationLevel.INFO,
                    category,
                    f"FPS ({fps}) is acceptable; >= {self.RECOMMENDED_FPS} Hz is recommended",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS, category, f"FPS ({fps}) meets requirements"
                )

        # Check robot type
        if "robot_type" not in info:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                "Robot type not specified in info.json",
            )

        # Check splits
        if "splits" in info:
            self._validate_splits(info["splits"])
        else:
            self.add_result(
                ValidationLevel.WARNING, category, "No data splits defined in info.json"
            )

        # Check features
        if "features" in info:
            self._validate_features(info["features"])

    def _validate_splits(self, splits: Dict):
        """Validate dataset splits including recovery/failure"""
        category = "Data Splits"

        # Check standard splits
        standard_splits = ["train", "val", "test"]
        for split in standard_splits:
            if split not in splits:
                # Splits can be introduced after submission, so this is only a note
                self.add_result(
                    ValidationLevel.INFO,
                    category,
                    f"Standard split '{split}' not defined (can be added later)",
                )

        # Check for recovery/failure splits (Open-H recommendation)
        if "recovery" in splits:
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                "Recovery examples split defined (Open-H best practice)",
            )
        else:
            self.add_result(
                ValidationLevel.INFO,
                category,
                "Consider adding recovery examples for improved robustness",
            )

        if "failure" in splits:
            self.add_result(
                ValidationLevel.INFO, category, "Failure examples split defined"
            )

    def _validate_features(self, features: Dict):
        """Validate dataset features for Open-H compliance"""
        category = "Dataset Features"

        # Check required features
        for required in self.REQUIRED_FEATURES:
            if required not in features:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Required feature '{required}' not found",
                    "This feature is essential for LeRobot compatibility",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Required feature '{required}' present",
                )

        # Check for image features with proper naming
        image_features = [
            k for k in features if k.startswith(self.RECOMMENDED_IMAGE_PREFIX)
        ]
        if not image_features:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                "No image features found with recommended prefix 'observation.images.'",
                "Use 'observation.images.xxx' naming for camera views",
            )
        else:
            for img_feature in image_features:
                self._validate_image_feature(img_feature, features[img_feature])

        # Check for healthcare-specific metadata
        healthcare_features = []
        for pattern in self.HEALTHCARE_META_PATTERNS:
            matching = [k for k in features if pattern in k]
            healthcare_features.extend(matching)

        if healthcare_features:
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                f"Per-frame metadata found: {', '.join(healthcare_features[:3])}",
            )
        else:
            self.add_result(
                ValidationLevel.INFO,
                category,
                "Consider adding per-frame metadata under observation.meta.* (e.g., observation.meta.action_source)",
            )

    def _validate_image_feature(self, feature_name: str, feature_info: Dict):
        """Validate individual image feature specifications"""
        category = "Image Features"

        if not isinstance(feature_info, dict):
            return

        # Check if video format is used
        if feature_info.get("dtype") == "video":
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                f"Feature '{feature_name}' uses efficient video format",
            )

        # Check resolution if shape is provided
        if "shape" in feature_info:
            shape = feature_info["shape"]
            if len(shape) >= 2:
                height, width = self._image_hw(feature_info)
                if height < self.MIN_RESOLUTION[0] or width < self.MIN_RESOLUTION[1]:
                    self.add_result(
                        ValidationLevel.WARNING,
                        category,
                        f"Feature '{feature_name}' resolution ({height}x{width}) below recommended minimum",
                        f"Consider using ≥{self.MIN_RESOLUTION[0]}p resolution",
                    )

    def validate_video_files(self):
        """Validate video files in the dataset"""
        category = "Video Files"
        videos_dir = self.dataset_path / "videos"

        if not videos_dir.exists():
            return

        video_files = list(videos_dir.glob("**/*.mp4"))

        if not video_files:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                "No MP4 video files found",
                "Ensure videos are properly encoded",
            )
            return

        self.add_result(
            ValidationLevel.SUCCESS, category, f"Found {len(video_files)} video files"
        )

        # Sample check on first few videos
        sample_size = min(3, len(video_files))
        for video_path in video_files[:sample_size]:
            self._validate_video_file(video_path)

    def _validate_video_file(self, video_path: Path):
        """Validate individual video file"""
        category = "Video Quality"

        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Cannot open video file: {video_path.name}",
                )
                return

            fps = cap.get(cv2.CAP_PROP_FPS)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

            cap.release()

            # Validate video properties
            if fps < self.MIN_FPS - 0.5:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    f"Video '{video_path.name}' FPS ({fps:.1f}) below the minimum ({self.MIN_FPS} Hz)",
                )

            if height < self.MIN_RESOLUTION[0]:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    f"Video '{video_path.name}' resolution ({height}x{width}) below recommended",
                )

            if frame_count == 0:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Video '{video_path.name}' has no frames",
                )

        except Exception as e:
            self.add_result(
                ValidationLevel.ERROR,
                category,
                f"Error validating video '{video_path.name}': {e}",
            )

    def validate_episodes(self):
        """Validate episodes metadata parquet files"""
        category = "Episodes"
        episodes_dir = self.dataset_path / "meta" / "episodes"

        if not episodes_dir.exists():
            return

        try:
            import pandas as pd
        except ImportError:
            self.add_result(
                ValidationLevel.INFO,
                category,
                "pandas not installed — skipping episodes validation",
                "Install with: pip install pandas pyarrow",
            )
            return

        try:
            episode_files = sorted(episodes_dir.glob("chunk-*/file-*.parquet"))
            if not episode_files:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    "No episode parquet files found in meta/episodes",
                )
                return

            episodes = pd.concat(
                [pd.read_parquet(f, engine="pyarrow") for f in episode_files],
                ignore_index=True,
            ).to_dict("records")

            if not episodes:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    "No episodes found in meta/episodes parquet files",
                )
                return

            self.add_result(
                ValidationLevel.SUCCESS, category, f"Found {len(episodes)} episodes"
            )

            # Check for task descriptions
            tasks = set()
            for ep in episodes:
                if "tasks" in ep:
                    # Handle tasks as a list
                    if isinstance(ep["tasks"], (list, np.ndarray)):
                        tasks.update(ep["tasks"])
                    else:
                        tasks.add(ep["tasks"])
                elif "task" in ep:
                    # Handle legacy single task format
                    tasks.add(ep["task"])

            if not tasks:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    "No task descriptions found in episodes",
                )
            else:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Found {len(tasks)} unique task(s): {', '.join(sorted(tasks))}",
                )

                # Check for recovery tasks (Open-H best practice)
                recovery_tasks = [task for task in tasks if "recovery" in task.lower()]
                if recovery_tasks:
                    self.add_result(
                        ValidationLevel.SUCCESS,
                        category,
                        f"Found {len(recovery_tasks)} recovery task(s) - excellent for robustness",
                    )
        except Exception as e:
            self.add_result(
                ValidationLevel.ERROR,
                category,
                f"Error reading meta/episodes parquet files: {e}",
            )

    def validate_timestamps(self):
        """Validate timestamp column in data parquet files.

        Checks for issues known to cause training/inference failures in
        downstream models:
        - Absolute Unix epoch timestamps stored as float32 (precision collapse)
        - Constant or near-constant timestamps across an episode
        - Non-monotonic timestamps
        - Non-strictly-monotonic timestamps (duplicate values)
        - Unreasonable spacing relative to declared FPS
        - Timestamps not relative to episode start
        """
        category = "Timestamps"
        data_dir = self.dataset_path / "data"

        if not data_dir.exists():
            self.add_result(
                ValidationLevel.ERROR, category, "Data directory not found, cannot validate timestamps"
            )
            return

        try:
            import pandas as pd
        except ImportError:
            self.add_result(
                ValidationLevel.INFO,
                category,
                "pandas not installed — skipping timestamp validation",
                "Install with: pip install pandas pyarrow",
            )
            return

        # Read FPS from info.json for spacing checks
        fps = None
        info_path = self.dataset_path / "meta" / "info.json"
        if info_path.exists():
            try:
                with open(info_path, "r", encoding="utf-8") as f:
                    info = json.load(f)
                raw_fps = info.get("fps")
                if raw_fps is not None:
                    try:
                        fps = float(raw_fps)
                        if fps <= 0:
                            self.add_result(
                                ValidationLevel.WARNING,
                                category,
                                f"Invalid fps value in info.json: {raw_fps}. "
                                "Skipping FPS-dependent timestamp checks.",
                            )
                            fps = None
                    except (TypeError, ValueError):
                        self.add_result(
                            ValidationLevel.WARNING,
                            category,
                            f"Non-numeric fps value in info.json: {raw_fps}. "
                            "Skipping FPS-dependent timestamp checks.",
                        )
                        fps = None
            except (json.JSONDecodeError, KeyError):
                pass

        chunk_dirs = sorted(data_dir.glob("chunk-*"))
        if not chunk_dirs:
            return

        parquet_files = []
        for chunk_dir in chunk_dirs:
            parquet_files.extend(sorted(chunk_dir.glob("file-*.parquet")))

        if not parquet_files:
            return

        files_to_check = parquet_files

        episodes_checked = 0
        episodes_with_errors = 0
        episodes_with_warnings = 0
        issue_summary = {
            "epoch_timestamps": [],
            "constant_timestamps": [],
            "low_uniqueness": [],
            "non_monotonic": [],
            "non_strictly_monotonic": [],
            "bad_spacing": [],
            "not_relative": [],
        }

        for pf in files_to_check:
            try:
                # Only these two columns are needed. Reading all of them also breaks groupby on datasets with
                # 2D array features (e.g. blur regions), which pandas loads as an extension dtype it cannot compare.
                import pyarrow.parquet as pq
                wanted = [c for c in ("timestamp", "episode_index") if c in pq.ParquetFile(pf).schema_arrow.names]
                df = pd.read_parquet(pf, engine="pyarrow", columns=wanted)
            except Exception as e:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    f"Could not read {pf.name}: {e}",
                )
                continue

            if "timestamp" not in df.columns:
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"{pf.name}: missing 'timestamp' column",
                )
                episodes_with_errors += 1
                continue

            if not np.issubdtype(df["timestamp"].dtype, np.number):
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"{pf.name}: timestamp column has non-numeric dtype ({df['timestamp'].dtype})",
                )
                episodes_with_errors += 1
                continue

            # v3.0: one parquet file holds multiple episodes — group frames by
            # episode_index and run the per-episode checks on each group
            if "episode_index" in df.columns:
                episode_groups = [
                    (f"episode_{int(ep_idx):06d}", ep_df)
                    for ep_idx, ep_df in df.groupby("episode_index", sort=True)
                ]
            else:
                episode_groups = [(pf.stem, df)]

            for ep_name, ep_df in episode_groups:
                ts_series = ep_df["timestamp"]
                ts = pd.to_numeric(ts_series, errors="coerce").to_numpy(dtype=np.float64)
                non_finite_count = int(np.sum(~np.isfinite(ts)))
                if non_finite_count > 0:
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"{ep_name}: timestamp contains {non_finite_count} NaN/Inf value(s)",
                    )
                    episodes_with_errors += 1
                    continue

                episodes_checked += 1
                n = len(ts)
                has_error = False
                has_warning = False

                if n < 2:
                    continue

                # --- Check 1: Absolute Unix epoch timestamps ---
                # float32 can only represent ~7 significant digits; Unix epoch
                # values (~1.7e9) lose all sub-second precision, collapsing
                # per-frame deltas to zero.
                if ts[0] > 1e6:
                    issue_summary["epoch_timestamps"].append(ep_name)
                    is_float32 = ts_series.dtype == np.float32
                    if is_float32:
                        self.add_result(
                            ValidationLevel.ERROR,
                            category,
                            f"{ep_name}: timestamps are absolute Unix epoch values "
                            f"(ts[0]={ts[0]:.1f}) stored as float32 — precision collapse "
                            f"makes per-frame deltas invisible to downstream models",
                            "Convert to relative timestamps (subtract episode start time) "
                            "or store as float64",
                        )
                        has_error = True
                    else:
                        self.add_result(
                            ValidationLevel.WARNING,
                            category,
                            f"{ep_name}: timestamps appear to be absolute Unix epoch values "
                            f"(ts[0]={ts[0]:.1f}) — downstream models expect relative timestamps "
                            f"starting near 0",
                            "Consider converting to relative timestamps (subtract episode start time)",
                        )
                        has_warning = True
                        issue_summary["not_relative"].append(ep_name)

                # --- Check 2: Constant or near-constant timestamps ---
                ts_min = float(np.min(ts))
                ts_max = float(np.max(ts))
                ts_range = ts_max - ts_min
                expected_duration = (n - 1) / fps if fps else None

                if ts_range == 0:
                    issue_summary["constant_timestamps"].append(ep_name)
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"{ep_name}: all {n} timestamps are identical ({ts[0]:.6f}) — "
                        f"video frame selection will always return frame 0",
                    )
                    has_error = True
                elif expected_duration and ts_range < expected_duration * 0.01:
                    issue_summary["constant_timestamps"].append(ep_name)
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"{ep_name}: timestamp range ({ts_range:.2e}s) is negligible "
                        f"compared to expected episode duration ({expected_duration:.2f}s at {fps} fps) "
                        f"— effectively constant",
                    )
                    has_error = True

                # --- Check 3: Uniqueness ---
                num_unique = len(np.unique(ts))
                uniqueness_ratio = num_unique / n

                if num_unique == 1 and n > 1:
                    pass  # already reported in constant check
                elif uniqueness_ratio < 0.5:
                    issue_summary["low_uniqueness"].append(ep_name)
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"{ep_name}: only {num_unique}/{n} unique timestamp values "
                        f"({uniqueness_ratio:.1%}) — most frames share timestamps, "
                        f"causing incorrect video frame lookups",
                    )
                    has_error = True
                elif uniqueness_ratio < 1.0:
                    issue_summary["non_strictly_monotonic"].append(ep_name)
                    num_duplicates = n - num_unique
                    self.add_result(
                        ValidationLevel.WARNING,
                        category,
                        f"{ep_name}: {num_duplicates} duplicate timestamp value(s) "
                        f"({num_unique}/{n} unique, {uniqueness_ratio:.1%}) — "
                        f"ideally each frame should have a distinct timestamp",
                    )
                    has_warning = True

                # --- Check 4: Monotonicity ---
                diffs = np.diff(ts)
                num_decreasing = int(np.sum(diffs < 0))
                if num_decreasing > 0:
                    issue_summary["non_monotonic"].append(ep_name)
                    first_decrease_idx = int(np.argmax(diffs < 0))
                    self.add_result(
                        ValidationLevel.ERROR,
                        category,
                        f"{ep_name}: timestamps are NOT monotonically increasing — "
                        f"{num_decreasing} decrease(s) found "
                        f"(first at index {first_decrease_idx}: "
                        f"{ts[first_decrease_idx]:.6f} -> {ts[first_decrease_idx+1]:.6f})",
                    )
                    has_error = True

                # --- Check 5: Spacing relative to FPS ---
                if fps and ts_range > 0 and num_unique > 1:
                    expected_spacing = 1.0 / fps
                    positive_diffs = diffs[diffs > 0]
                    if len(positive_diffs) > 0:
                        mean_spacing = float(np.mean(positive_diffs))
                        ratio = mean_spacing / expected_spacing
                        if ratio > 5.0 or ratio < 0.1:
                            issue_summary["bad_spacing"].append(ep_name)
                            self.add_result(
                                ValidationLevel.WARNING,
                                category,
                                f"{ep_name}: mean timestamp spacing ({mean_spacing:.4f}s) "
                                f"deviates significantly from expected 1/{fps}={expected_spacing:.4f}s "
                                f"(ratio: {ratio:.1f}x)",
                                "This may indicate timestamps in wrong units or from a "
                                "different clock source",
                            )
                            has_warning = True

                # --- Check 6: Relative timestamps (should start near 0) ---
                if 0 < ts[0] <= 1e6:
                    if ts[0] > 60.0:
                        issue_summary["not_relative"].append(ep_name)
                        self.add_result(
                            ValidationLevel.WARNING,
                            category,
                            f"{ep_name}: first timestamp is {ts[0]:.2f}s — "
                            f"timestamps may not be relative to episode start",
                            "LeRobot defaults to frame_index/fps (starting at 0.0) when "
                            "no explicit timestamp is provided; most datasets follow this convention",
                        )
                        has_warning = True

                if has_error:
                    episodes_with_errors += 1
                elif has_warning:
                    episodes_with_warnings += 1

        # --- Aggregate summary ---
        if episodes_checked == 0:
            return

        total_issues = episodes_with_errors + episodes_with_warnings
        if total_issues == 0:
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                f"All {episodes_checked} checked episodes have valid timestamps "
                f"(monotonically increasing, unique per frame, relative to episode start)",
            )
        else:
            if episodes_with_errors > 0:
                broken_types = []
                if issue_summary["epoch_timestamps"]:
                    broken_types.append(
                        f"{len(issue_summary['epoch_timestamps'])} with absolute epoch values"
                    )
                if issue_summary["constant_timestamps"]:
                    broken_types.append(
                        f"{len(issue_summary['constant_timestamps'])} with constant/collapsed timestamps"
                    )
                if issue_summary["low_uniqueness"]:
                    broken_types.append(
                        f"{len(issue_summary['low_uniqueness'])} with very low uniqueness"
                    )
                if issue_summary["non_monotonic"]:
                    broken_types.append(
                        f"{len(issue_summary['non_monotonic'])} with non-monotonic values"
                    )
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Timestamp issues found in {episodes_with_errors}/{episodes_checked} "
                    f"checked episodes: {'; '.join(broken_types)}",
                    "Broken timestamps may cause downstream models "
                    "to always select the same video frame, "
                    "producing static/frozen training data. Fix the dataset's "
                    "timestamp column or ensure the training pipeline has a "
                    "fallback (e.g. frame_index / fps).",
                )

            if episodes_with_warnings > 0:
                warn_types = []
                if issue_summary["non_strictly_monotonic"]:
                    warn_types.append(
                        f"{len(issue_summary['non_strictly_monotonic'])} with duplicate timestamps"
                    )
                if issue_summary["bad_spacing"]:
                    warn_types.append(
                        f"{len(issue_summary['bad_spacing'])} with unexpected spacing"
                    )
                if issue_summary["not_relative"]:
                    warn_types.append(
                        f"{len(issue_summary['not_relative'])} with non-relative timestamps"
                    )
                if warn_types:
                    self.add_result(
                        ValidationLevel.WARNING,
                        category,
                        f"Timestamp warnings in {episodes_with_warnings}/{episodes_checked} "
                        f"checked episodes: {'; '.join(warn_types)}",
                    )

        self.add_result(
            ValidationLevel.INFO,
            category,
            f"Checked {episodes_checked} episode(s) across {len(files_to_check)} parquet file(s) "
            f"for timestamp integrity.",
        )

    def validate_data_synchronization(self):
        """Check for data synchronization documentation and timestamps"""
        category = "Data Synchronization"

        # Check if timestamps are mentioned in info.json
        info_path = self.dataset_path / "meta" / "info.json"
        if info_path.exists():
            try:
                with open(info_path, "r") as f:
                    info = json.load(f)

                # Check for tolerance_s parameter (indicates sync consideration)
                if "tolerance_s" in info:
                    tolerance = info["tolerance_s"]
                    self.add_result(
                        ValidationLevel.SUCCESS,
                        category,
                        f"Synchronization tolerance specified: {tolerance}s",
                    )
            except json.JSONDecodeError:
                # Already reported in validate_info_json
                pass

        # Check README for synchronization documentation
        readme_path = self.dataset_path / "meta" / "README.md"
        if readme_path.exists():
            with open(readme_path, "r", encoding="utf-8") as f:
                content = f.read().lower()

            if "synchron" in content or "timestamp" in content:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    "Synchronization documentation found in README",
                )
            else:
                self.add_result(
                    ValidationLevel.WARNING,
                    category,
                    "No synchronization documentation found in README",
                    "Document synchronization methods as per Open-H requirements",
                )

    def validate_lerobot_compatibility(self):
        """Validate dataset can be loaded with LeRobot locally"""
        category = "LeRobot Compatibility"

        try:
            # Load dataset from local path only - no remote access

            # Create repo_id in the form: parent_folder/child_folder
            # (folder names such as "session=..." are not valid repo ids: only the name is used, root= does the loading)
            import re
            repo_id = "/".join(
                re.sub(r"[^A-Za-z0-9_.-]", "_", part).strip("-.") or "dataset"
                for part in str(self.dataset_path).split("/")[-2:]
            )

            # Try to load the dataset locally without any remote access
            # Set local_files_only=True to prevent any HuggingFace API calls
            dataset = LeRobotDataset(
                repo_id,
                root=str(self.dataset_path),
                video_backend="pyav",
            )

            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                "Dataset structure is compatible with LeRobot v3.0",
            )

            # Check dataset properties
            if hasattr(dataset, "__len__"):
                dataset_len = len(dataset)
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Dataset contains {dataset_len} frames",
                )

            # Check if dataset has required attributes
            if hasattr(dataset, "features"):
                self.add_result(
                    ValidationLevel.SUCCESS, category, "Dataset features accessible"
                )

        except Exception as e:
            self.add_result(
                ValidationLevel.ERROR,
                category,
                f"Error loading dataset: {e}",
            )
            # Only validate structure, not actual loading
            self._validate_lerobot_structure()


    def _validate_lerobot_structure(self):
        """Manually validate LeRobot dataset structure without loading"""
        category = "LeRobot Structure"

        # Check for essential LeRobot v3.0 files
        required_files = {
            "data": "Main data file",
            "meta/info.json": "Dataset information",
            # meta/stats.json and meta/tasks.parquet are reported by validate_metadata_files
            "meta/episodes": "Episode information",
        }

        all_present = True
        for file_path, description in required_files.items():
            full_path = self.dataset_path / file_path
            if not full_path.exists():
                all_present = False
                self.add_result(
                    ValidationLevel.ERROR,
                    category,
                    f"Missing {description}: {file_path}",
                )

        if all_present:
            self.add_result(
                ValidationLevel.SUCCESS,
                category,
                "All required LeRobot v3.0 files present",
            )

        # Check video directory structure
        videos_dir = self.dataset_path / "videos"
        if videos_dir.exists():
            video_files = list(videos_dir.glob("**/*.mp4"))
            if video_files:
                self.add_result(
                    ValidationLevel.SUCCESS,
                    category,
                    f"Video directory contains {len(video_files)} MP4 files",
                )
        # Validate parquet files in chunk directories
        data_dir = self.dataset_path / "data"
        if data_dir.exists():
            chunk_dirs = list(data_dir.glob("chunk-*"))
            if chunk_dirs:
                try:
                    import pandas as pd

                    total_rows = 0
                    parquet_files = []

                    for chunk_dir in chunk_dirs:
                        data_files = list(chunk_dir.glob("file-*.parquet"))
                        parquet_files.extend(data_files)

                        # Read a sample file to check structure
                        if data_files:
                            sample_file = data_files[0]
                            df = pd.read_parquet(sample_file, engine="pyarrow")
                            total_rows += len(df)

                            # Check for essential columns (only once)
                            if chunk_dir == chunk_dirs[0]:
                                essential_cols = [
                                    "episode_index",
                                    "frame_index",
                                    "timestamp",
                                ]
                    for col in essential_cols:
                        if col not in df.columns:
                            self.add_result(
                                ValidationLevel.WARNING,
                                category,
                                f"Data parquet missing expected column: {col}",
                            )

                        if parquet_files:
                            self.add_result(
                                ValidationLevel.SUCCESS,
                                category,
                                f"Data parquet files readable, sample contains {total_rows} rows",
                            )

                except ImportError:
                    self.add_result(
                        ValidationLevel.INFO,
                        category,
                        "pandas/pyarrow not installed - skipping parquet validation",
                        "Install with: pip install pandas pyarrow",
                    )
                except Exception as e:
                    self.add_result(
                        ValidationLevel.WARNING,
                        category,
                        f"Could not read data parquet files: {str(e)[:100]}",
                    )

    # ------------------------------------------------------------------
    # Video-command lag (see the module-level notes above _lag_of)
    # ------------------------------------------------------------------

    def validate_video_command_sync(self):
        """Measure the offset between image motion and command motion.

        A check of the timestamp columns cannot find this defect: stored rows
        can pair each frame with commands from a different time while all
        timestamps are regular.
        """
        category = "Video-Command Sync"
        opts = self.sync_options
        if not opts["enabled"]:
            self.add_result(ValidationLevel.INFO, category, "Lag check skipped (--skip-sync-check)")
            return
        try:
            import av  # noqa: F401
            import pandas as pd  # noqa: F401
        except ImportError:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                "PyAV or pandas not installed: video-command lag not measured",
                "Install with: pip install av pandas pyarrow",
            )
            return

        info, fps = self._info(), self._fps()
        features = info.get("features", {})
        videos = self._video_features()
        episodes = self._episodes()
        if fps is None or "action" not in features or not videos or episodes is None:
            self.add_result(
                ValidationLevel.INFO,
                category,
                "Lag not measured: needs fps, an 'action' feature, a video feature and episode metadata",
            )
            return
        camera = opts["camera"] or videos[0]
        if camera not in videos:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                f"--lag-camera '{camera}' is not a video feature; choose one of {videos}",
            )
            return

        action_names = _feature_names(features.get("action"))
        state_names = _feature_names(features.get("observation.state"))
        columns = ["action"] + (["observation.state"] if "observation.state" in features else [])
        df = self._frames(columns)
        if "action" not in df.columns or "episode_index" not in df.columns:
            return
        episode_rows = {int(r["episode_index"]): r for r in episodes.to_dict("records")}

        seg_rows = round(LAG_SEGMENT_S * fps)
        min_rows = round(LAG_MIN_SEGMENT_FACTOR * LAG_MAX_S * fps)
        min_active = round(LAG_MIN_ACTIVE_S * fps)
        lengths = df.groupby("episode_index").size()
        # Sets of short episodes are read once per episode. With fewer than 3 episodes that
        # can never give the 3 readings a verdict needs, so such datasets are cut into segments.
        long_mode = float(np.median(lengths)) / fps >= 2 * LAG_SEGMENT_S or len(lengths) < 3

        # Command signals and the candidate segments
        signals, candidates, method, has_flags = {}, [], None, False
        total_segments, skipped = 0, {"too short": 0, "too little active control": 0}
        for ep, group in df.groupby("episode_index", sort=True):
            action = self._stack(group["action"])
            state = self._stack(group["observation.state"]) if "observation.state" in group else None
            command, method = _command_signal(action, action_names)
            idle, flags = _idle_rows(action, state, action_names, state_names)
            has_flags = has_flags or flags
            if flags:
                active = ~idle
            else:  # no clutch / engagement flags: active = rows with command motion
                active = command > 0.05 * (np.percentile(command, 95) + 1e-12)
            command = command.copy()
            command[idle] = 0.0
            signals[int(ep)] = command
            starts = range(0, len(command), seg_rows) if long_mode else [0]
            for first in starts:
                total_segments += 1
                n = min(seg_rows, len(command) - first)
                if n < min_rows:
                    skipped["too short"] += 1
                elif int(active[first : first + n].sum()) < min_active:
                    skipped["too little active control"] += 1
                else:
                    candidates.append((int(ep), first, n, float(active[first : first + n].sum() / fps)))

        selected = candidates
        if len(candidates) > opts["max_segments"]:
            picks = np.unique(np.linspace(0, len(candidates) - 1, opts["max_segments"]).round().astype(int))
            selected = [candidates[i] for i in picks]

        readings, failures = [], []
        for ep, first, n, active_s in selected:
            location = self._video_location(episode_rows.get(ep, {"episode_index": ep}), camera)
            if location is None:
                failures.append(f"episode {ep}: video file not found")
                continue
            path, start = location
            try:
                motion = _image_motion(path, start + first / fps, n, fps)
            except Exception as e:  # decoding problems are reported, not fatal
                failures.append(f"episode {ep} @ {first / fps:.0f} s: {e}")
                continue
            reading = _lag_of(signals[ep][first : first + n], motion, fps)
            reading.update({"episode": ep, "start_s": first / fps, "rows": n, "active_s": active_s})
            readings.append(reading)

        self._report_lag(category, readings, failures, skipped, total_segments, candidates,
                         selected, method, camera, long_mode, fps)
        if opts["jaw"]:
            self._jaw_response(df, action_names, state_names, episode_rows, camera, fps)

    def _report_lag(self, category, readings, failures, skipped, total_segments, candidates,
                    selected, method, camera, long_mode, fps):
        """Apply the pass / warn / fail rules."""
        opts = self.sync_options
        unit = "60 s segments" if long_mode else "episodes (first 60 s each)"
        validated = method == "position"
        note = (
            "" if validated else
            f" [command signal '{method}': the bands come from hand-controller positions; for this "
            "signal readings are reported, not judged, except video clearly ahead of the commands]"
        )

        def emit(level, message, details=None, physical=False):
            # physical=True: the rule holds for any robot (video cannot lead the commands)
            if not validated and level != ValidationLevel.SUCCESS:
                level = ValidationLevel.WARNING if physical else ValidationLevel.INFO
            self.add_result(level, category, message + (note if level != ValidationLevel.SUCCESS else ""), details)

        if failures:
            self.add_result(
                ValidationLevel.WARNING,
                category,
                f"{len(failures)} segment(s) could not be decoded",
                "; ".join(failures[:5]),
            )
        lags = np.array([r["lag"] for r in readings])
        corrs = np.array([r["corr"] for r in readings])
        # A too-short piece (the tail of a recording) says nothing about the data: not counted
        long_enough = total_segments - skipped["too short"]
        measurable_share = len(candidates) / long_enough if long_enough else 0.0
        decoded_share = len(readings) / len(selected) if selected else 0.0
        coverage = measurable_share * decoded_share
        summary = (
            f"camera {camera}, command signal '{method}', {unit}: {len(readings)} measured of "
            f"{total_segments} ({len(selected)} selected of {len(candidates)} measurable; skipped: "
            + ", ".join(f"{v} {k}" for k, v in skipped.items()) + ")"
        )
        if len(readings):
            summary += (
                f"; median lag {np.median(lags):+.3f} s, 10th-90th percentile "
                f"{np.percentile(lags, 10):+.3f} to {np.percentile(lags, 90):+.3f} s, "
                f"sd {lags.std():.3f} s, weak readings (corr < {LAG_MIN_CORR}) "
                f"{int((corrs < LAG_MIN_CORR).sum())}"
            )
        self.add_result(ValidationLevel.INFO, category, "Lag measurement: " + summary)
        if opts.get("json_out"):
            try:
                with open(opts["json_out"], "w", encoding="utf-8") as f:
                    json.dump({"summary": summary, "fps": fps, "camera": camera, "method": method,
                               "mode": unit, "readings": readings}, f, indent=1)
            except OSError as e:
                self.add_result(ValidationLevel.WARNING, category, f"Could not write --lag-json: {e}")

        if len(readings) < 3 or coverage < 0.5:
            reasons = []
            if len(readings) < 3:
                reasons.append(f"only {len(readings)} reading(s), at least 3 needed")
            if coverage < 0.5:
                reasons.append(f"only {coverage:.0%} of the {unit} that are long enough could be measured, "
                               "at least half needed")
            self.add_result(
                ValidationLevel.WARNING,
                category,
                "Video-command lag INCONCLUSIVE: " + "; ".join(reasons),
                "The check needs active, varied command motion (at least 15 s per segment). "
                "Record longer active stretches, or verify the pairing of frames and commands by hand.",
            )
            return

        # Spread: the inter-quartile range scaled to a standard deviation (IQR / 1.349). The
        # plain sd is carried by a few far-off readings on scenes with weak correlation: a set
        # in step read sd 0.36 s but 0.025 s here, a set with a varying offset 0.24 s in both.
        median = float(np.median(lags))
        spread = float((np.percentile(lags, 75) - np.percentile(lags, 25)) / 1.349)
        lo_p, hi_p = opts["median_pass"]
        lo_w, hi_w = opts["median_warn"]
        if lo_p <= median <= hi_p:
            emit(ValidationLevel.SUCCESS, f"Median lag {median:+.3f} s within the pass band {lo_p:+.3f} to {hi_p:+.3f} s")
        elif lo_w <= median <= hi_w:
            emit(ValidationLevel.WARNING, f"Median lag {median:+.3f} s outside the pass band "
                 f"({lo_p:+.3f} to {hi_p:+.3f} s) but within {lo_w:+.3f} to {hi_w:+.3f} s")
        elif median < lo_w:
            # Holds for any robot: the image cannot change before the command
            emit(ValidationLevel.ERROR,
                 f"Median lag {median:+.3f} s: the video is ahead of the commands, which cannot be real. "
                 "Frames and commands of the same row come from different times.",
                 "A regular timestamp column does not rule this out. Re-pair the streams from the capture clocks.",
                 physical=True)
        else:
            emit(ValidationLevel.ERROR, f"Median lag {median:+.3f} s: the image follows the commands later than "
                 f"{hi_w:+.3f} s",
                 "If this system has a known larger delay, set --lag-median-pass / --lag-median-warn.")

        text = f"Lag spread {spread:.3f} s (inter-quartile range / 1.349; plain sd {lags.std():.3f} s)"
        if spread <= LAG_SD_PASS:
            emit(ValidationLevel.SUCCESS, f"{text} ≤ {LAG_SD_PASS} s")
        elif spread <= LAG_SD_WARN:
            emit(ValidationLevel.WARNING, f"{text} above {LAG_SD_PASS} s")
        else:
            emit(ValidationLevel.ERROR, f"{text} above {LAG_SD_WARN} s: "
                 "the offset is not constant across the dataset")

        if len(lags) >= 6:
            # Medians of the first and last third, each of at least 3 readings: with 2 the
            # median is the mean, and one far-off reading reads as drift.
            third = max(len(lags) // 3, 3)
            drift = float(np.median(lags[-third:]) - np.median(lags[:third]))
            where = "across the recording" if long_mode else "along the episode index"
            if abs(drift) <= LAG_DRIFT_PASS:
                emit(ValidationLevel.SUCCESS, f"Lag drift {where}: {drift:+.3f} s")
            elif abs(drift) <= LAG_DRIFT_WARN:
                emit(ValidationLevel.WARNING, f"Lag drift {where}: {drift:+.3f} s (beyond ±{LAG_DRIFT_PASS} s)")
            else:
                emit(ValidationLevel.ERROR, f"Lag drift {where}: {drift:+.3f} s (beyond ±{LAG_DRIFT_WARN} s): "
                     "the offset at the end differs from the offset at the start (e.g. the clocks of "
                     "video and commands drift apart)")

        lo_s, hi_s = opts["segment_band"]
        strong = [r for r in readings if r["corr"] >= LAG_MIN_CORR]
        outside = [r for r in strong if not lo_s <= r["lag"] <= hi_s]
        listing = ", ".join(f"ep {r['episode']} @ {r['start_s']:.0f} s: {r['lag']:+.3f} s" for r in outside[:10])
        if long_mode:
            if outside:
                emit(ValidationLevel.ERROR, f"{len(outside)} of {len(strong)} clear segment readings outside "
                     f"{lo_s:+.3f} to {hi_s:+.3f} s", listing)
            elif strong:
                emit(ValidationLevel.SUCCESS, f"All {len(strong)} clear segment readings within {lo_s:+.3f} to {hi_s:+.3f} s")
        else:
            # Short episodes can read wrong by a whole second: report, do not fail on single episodes
            if outside:
                self.add_result(ValidationLevel.INFO, category,
                                f"{len(outside)} single episode(s) read outside {lo_s:+.3f} to {hi_s:+.3f} s "
                                "(single short episodes can misread; judged by median, spread and neighbours)",
                                listing)
            smooth = _running_median(lags, 5)
            jumps = [i for i in range(1, len(smooth)) if abs(smooth[i] - smooth[i - 1]) > 0.1]
            if jumps:
                emit(ValidationLevel.WARNING,
                     f"The lag jumps by more than 0.1 s between neighbouring episodes at {len(jumps)} place(s)",
                     ", ".join(f"before episode {readings[i]['episode']}: {smooth[i - 1]:+.3f} -> {smooth[i]:+.3f} s"
                               for i in jumps[:10]))

    def _jaw_response(self, df, action_names, state_names, episode_rows, camera, fps):
        """Image response around gripper (jaw) command onsets."""
        import pandas as pd

        category = "Video-Command Sync"
        grippers = [i for i, n in enumerate(action_names) if any(t in n.lower() for t in GRIPPER_TOKENS)]
        if not grippers:
            self.add_result(ValidationLevel.INFO, category,
                            "Jaw response not applicable: no gripper command in 'action' "
                            f"(names containing {', '.join(GRIPPER_TOKENS)})")
            return
        actions = {int(ep): self._stack(g["action"]) for ep, g in df.groupby("episode_index", sort=True)}
        values = np.concatenate([a[:, grippers] for a in actions.values()])
        if np.nanmax(values) - np.nanmin(values) > 2.0:
            self.add_result(ValidationLevel.INFO, category,
                            "Jaw response not measured: gripper commands are not on a 0-1 scale, "
                            "the event thresholds do not apply")
            return
        flat, step = round(JAW_FLAT_S * fps), round(JAW_STEP_S * fps)
        refractory = round(JAW_REFRACTORY_S * fps)
        before, after = round(JAW_CLEAN_BEFORE_S * fps), round(JAW_CLEAN_AFTER_S * fps)
        clip_before, clip_after = round(JAW_CLIP_BEFORE_S * fps), round(JAW_CLIP_AFTER_S * fps)
        margin_before, margin_after = max(flat, before, clip_before), max(step, after, clip_after)

        events = {"closing": [], "opening": []}
        states = {int(ep): self._stack(g["observation.state"]) for ep, g in df.groupby("episode_index")} \
            if "observation.state" in df.columns else {}
        for ep, action in actions.items():
            idle, _ = _idle_rows(action, states.get(ep), action_names, state_names)
            rows = len(action)
            if rows <= margin_before + margin_after:
                continue
            for side in grippers:
                x = pd.Series(action[:, side])
                past = (x.rolling(flat + 1).max() - x.rolling(flat + 1).min()).to_numpy()
                # the onset is the last flat row: the window one row longer is no longer flat
                departs = np.roll((x.rolling(flat + 2).max() - x.rolling(flat + 2).min()).to_numpy(), -1)
                change = np.zeros(rows)
                for k in range(1, step + 1):
                    shifted = np.roll(x.to_numpy(), -k) - x.to_numpy()
                    shifted[rows - k:] = 0
                    change = np.where(np.abs(shifted) > np.abs(change), shifted, change)
                candidates = np.flatnonzero((past <= JAW_FLAT_RANGE) & (departs > JAW_FLAT_RANGE)
                                            & (np.abs(change) >= JAW_STEP_MIN))
                last = -10**9
                for i in candidates:
                    if i < margin_before or i >= rows - margin_after or i - last < refractory:
                        continue
                    window = slice(i - before, i + after + 1)
                    if idle[window].any():
                        continue
                    if any(np.ptp(action[window, o]) > JAW_FLAT_RANGE for o in grippers if o != side):
                        continue
                    events["closing" if change[i] < 0 else "opening"].append((ep, int(i)))
                    last = i

        count = clip_before + clip_after + 1
        times = (np.arange(1, count) - clip_before) / fps
        window = np.abs(times) <= JAW_PEAK_WINDOW_S
        rng = np.random.default_rng(0)
        for kind, found in events.items():
            if len(found) < JAW_MIN_EVENTS:
                self.add_result(ValidationLevel.INFO, category,
                                f"Jaw {kind} response not measured: {len(found)} clean events "
                                f"(needs {JAW_MIN_EVENTS})")
                continue
            if len(found) > self.sync_options["jaw_max_events"]:
                picks = np.linspace(0, len(found) - 1, self.sync_options["jaw_max_events"]).round().astype(int)
                found = [found[i] for i in np.unique(picks)]
            curves = []
            for ep, i in found:
                location = self._video_location(episode_rows.get(ep, {"episode_index": ep}), camera)
                if location is None:
                    continue
                path, start = location
                try:
                    clip = np.stack(list(_grey_frames(path, start + (i - clip_before) / fps, count, fps, JAW_FRAME_SIZE)))
                except Exception as e:  # counted via the number of decoded events below
                    if self.verbose:
                        print(f"    jaw event episode {ep} row {i}: {e}")
                    continue
                diff = np.abs(np.diff(clip, axis=0))
                total = diff.sum(axis=0)
                top = total >= np.quantile(total, 1 - JAW_TOP_PIXELS)
                curve = diff[:, top].mean(axis=1)
                curves.append(curve / (curve.mean() + 1e-12))
            if len(curves) < JAW_MIN_EVENTS:
                self.add_result(ValidationLevel.INFO, category,
                                f"Jaw {kind} response not measured: {len(curves)} events decoded")
                continue
            curves = np.array(curves)

            def peak(c):
                smooth = np.convolve(c.mean(axis=0), np.ones(3) / 3, mode="same")
                return float(times[window][np.argmax(smooth[window])])

            t = peak(curves)
            boot = [peak(curves[rng.integers(0, len(curves), len(curves))]) for _ in range(JAW_BOOTSTRAP)]
            lo, hi = np.percentile(boot, [2.5, 97.5])
            message = (f"Jaw {kind} response peaks {t:+.3f} s after the command "
                       f"(95 % interval {lo:+.3f} to {hi:+.3f} s, {len(curves)} events)")
            edge = times[window][[0, -1]]
            if hi - lo > JAW_MAX_INTERVAL or t in edge or lo in edge or hi in edge:
                # No clean peak (seen for closing commands on teleoperated scenes): decides nothing.
                # A maximum on the window's edge is the edge of a rising or falling slope, not a peak.
                why = (f"interval wider than {JAW_MAX_INTERVAL} s" if hi - lo > JAW_MAX_INTERVAL
                       else f"maximum on the edge of the ±{JAW_PEAK_WINDOW_S} s window")
                self.add_result(ValidationLevel.INFO, category,
                                message + f": no clean peak ({why}), not judged")
            elif JAW_PASS[0] <= t <= JAW_PASS[1]:
                self.add_result(ValidationLevel.SUCCESS, category, message)
            elif t <= JAW_FAIL_AT_OR_BEFORE:
                self.add_result(ValidationLevel.ERROR, category, message + ": the image changes at or before "
                                "the command, so frames and commands are not paired in time")
            else:
                self.add_result(ValidationLevel.WARNING, category,
                                message + f" (expected {JAW_PASS[0]:+.3f} to {JAW_PASS[1]:+.3f} s)")

    # ------------------------------------------------------------------
    # Checks from the Open-H-Hospital data recommendations
    # ------------------------------------------------------------------

    def validate_capture_clocks(self):
        """Raw capture clocks: presence, monotonicity, gaps, offsets between
        streams, repeated frames (recommendations section 1)."""
        import pyarrow.parquet as pq

        category = "Capture Clocks"
        fps = self._fps()
        files = sorted((self.dataset_path / "data").glob("chunk-*/file-*.parquet"))
        if not files or fps is None:
            return
        columns = list(pq.read_schema(files[0]).names)
        stamps = [c for c in columns if c.endswith("_ns") and "stamp" in c.lower()]
        repeats = [c for c in columns if "repeated" in c.lower()]
        if "observation.meta.host_stamp_ns" not in columns:
            self.add_result(
                ValidationLevel.WARNING, category,
                "Raw capture clock 'observation.meta.host_stamp_ns' not found",
                "Preserve the acquisition clock of the reference (video) stream as int64 Unix-epoch "
                "nanoseconds, plus observation.meta.<stream>_stamp_ns per additionally resampled stream",
            )
        if not stamps:
            return
        reference = ("observation.meta.host_stamp_ns" if "observation.meta.host_stamp_ns" in stamps
                     else next((s for s in stamps if "video" in s.lower()), stamps[0]))
        df = self._frames(stamps + repeats)
        frame = 1.0 / fps
        values = {}
        for s in stamps:
            column = df[s]
            first = column.iloc[0] if len(column) else 0
            if column.dtype == object and isinstance(first, (list, tuple, np.ndarray)):
                inner = np.asarray(first)  # shape-[1] features can be stored as one-element lists
                if np.issubdtype(inner.dtype, np.integer):
                    values[s] = np.array([int(np.asarray(v).reshape(-1)[0]) for v in column], dtype=np.int64)
                    continue
            if np.issubdtype(column.dtype, np.integer):
                values[s] = column.to_numpy().astype(np.int64)
            else:
                self.add_result(ValidationLevel.WARNING, category,
                                f"'{s}' is {column.dtype}, expected int64 nanoseconds (float loses precision)")
                values[s] = self._stack(column)[:, 0]
        episodes = df["episode_index"].to_numpy() if "episode_index" in df else np.zeros(len(df))
        boundary = np.r_[True, episodes[1:] != episodes[:-1]]

        for s, v in values.items():
            step = np.diff(v) / 1e9
            step = step[~boundary[1:]]
            if not len(step):
                continue
            backwards, repeated = int((step < 0).sum()), int((step == 0).sum())
            gaps = int((step > 2.5 * frame).sum())
            text = (f"'{s}': step min {step.min():.4f} / median {np.median(step):.4f} / max {step.max():.4f} s; "
                    f"{backwards} backward, {repeated} repeated, {gaps} gap(s) > 2.5 frames")
            if backwards:
                self.add_result(ValidationLevel.ERROR, category, text + " — the clock jumps backwards")
            elif gaps or (s == reference and repeated):
                self.add_result(ValidationLevel.WARNING, category, text)
            else:
                self.add_result(ValidationLevel.SUCCESS, category, text)

        for s in stamps:
            if s == reference:
                continue
            delta = (values[s] - values[reference]) / 1e9
            text = (f"'{s}' minus '{reference}': min {delta.min():+.4f} / median {np.median(delta):+.4f} / "
                    f"max {delta.max():+.4f} s")
            if np.abs(delta).max() <= frame + 1e-9:
                self.add_result(ValidationLevel.SUCCESS, category, text + " (within one frame on every row)")
            else:
                bad = int((np.abs(delta) > frame + 1e-9).sum())
                self.add_result(ValidationLevel.ERROR, category,
                                text + f": {bad} row(s) differ by more than one frame ({frame:.4f} s)",
                                "Each row's streams must be captured within one frame of each other")

        for r in repeats:
            share = float((self._stack(df[r])[:, 0] > 0.5).mean())
            level = ValidationLevel.SUCCESS if share < 0.001 else ValidationLevel.ERROR
            self.add_result(level, category, f"'{r}': {share:.3%} of rows are repeated frames (limit 0.1 %)")

        videos = self._video_features()
        if len(videos) > 1 and len(stamps) == 1:
            self.add_result(ValidationLevel.INFO, category,
                            f"{len(videos)} cameras but one capture clock: consider "
                            "observation.meta.<camera>_stamp_ns per camera")

    def validate_calibration(self):
        """Camera intrinsics / extrinsics and robot description."""
        category = "Calibration"
        features = self._info().get("features", {})
        cameras = [k for k, v in features.items()
                   if k.startswith(self.RECOMMENDED_IMAGE_PREFIX) and isinstance(v, dict)
                   and v.get("dtype") in ("video", "image")]
        calib_dir = self.dataset_path / "meta" / "calibration"
        intrinsics_path = calib_dir / "camera_intrinsics.json"
        # Rig calibration written by the Apian pipeline (K as 3x3 row-major, D, per-camera size and source)
        rig_path = self.dataset_path / "meta" / "camera_calibration.json"
        use_rig = cameras and not intrinsics_path.exists() and rig_path.exists()
        if cameras and not intrinsics_path.exists() and not use_rig:
            other = [p.relative_to(self.dataset_path).as_posix() for p in (self.dataset_path / "meta").glob("*calib*")
                     if p.is_file()]
            self.add_result(ValidationLevel.WARNING, category,
                            "No camera intrinsics at meta/calibration/camera_intrinsics.json"
                            + (f" (found {', '.join(other)}: convert it to the Open-H format)" if other else ""),
                            "Needed for depth, 3D reconstruction and undistortion; see README 'Camera Intrinsics'")
        elif cameras:
            try:
                with open(rig_path if use_rig else intrinsics_path, encoding="utf-8") as f:
                    intrinsics = json.load(f)
            except (OSError, json.JSONDecodeError) as e:
                self.add_result(ValidationLevel.ERROR, category,
                                f"Unreadable {'camera_calibration' if use_rig else 'camera_intrinsics'}.json: {e}")
                intrinsics = {}
            if use_rig:
                converted = {}
                for name, c in (intrinsics.get("cameras") or {}).items():
                    try:
                        K = c["K"]
                        converted[f"{self.RECOMMENDED_IMAGE_PREFIX}{name}"] = {
                            "fx": K[0], "fy": K[4], "cx": K[2], "cy": K[5], "width": c["width"],
                            "height": c["height"], "distortion_model": c["distortion_model"],
                            "distortion_coeffs": c.get("D", []),
                        }
                    except (KeyError, IndexError, TypeError):
                        pass  # reported below as missing intrinsics
                intrinsics = converted
                self.add_result(ValidationLevel.INFO, category,
                                "Intrinsics read from meta/camera_calibration.json; the Open-H location is "
                                "meta/calibration/camera_intrinsics.json")
            for cam in cameras:
                entry = intrinsics.get(cam)
                if not isinstance(entry, dict):
                    self.add_result(ValidationLevel.WARNING, category, f"No intrinsics for '{cam}'")
                    continue
                missing = [k for k in ("fx", "fy", "cx", "cy", "width", "height", "distortion_model")
                           if k not in entry]
                if missing:
                    self.add_result(ValidationLevel.WARNING, category,
                                    f"Intrinsics of '{cam}' lack {', '.join(missing)}")
                    continue
                problems = []
                shape = list(features[cam].get("shape", []))
                if shape and not {int(entry["width"]), int(entry["height"])} <= {int(s) for s in shape}:
                    problems.append(f"size {entry['width']}x{entry['height']} does not match feature shape {shape}")
                if not (float(entry["fx"]) > 0 and float(entry["fy"]) > 0):
                    problems.append("fx / fy not positive")
                if not 0 < float(entry["cx"]) < float(entry["width"]) or not 0 < float(entry["cy"]) < float(entry["height"]):
                    problems.append("principal point outside the image")
                model = str(entry["distortion_model"]).lower()
                coeffs = entry.get("distortion_coeffs", [])
                expected = self.KNOWN_DISTORTION_MODELS.get(model)
                if expected is None:
                    self.add_result(ValidationLevel.INFO, category,
                                    f"'{cam}': distortion model '{model}' is not a common name; document it in meta/README.md")
                elif len(coeffs) not in (expected if isinstance(expected, tuple) else (expected,)):
                    problems.append(f"{len(coeffs)} coefficients for model '{model}'")
                if problems:
                    self.add_result(ValidationLevel.WARNING, category, f"Intrinsics of '{cam}': " + "; ".join(problems))
                else:
                    self.add_result(ValidationLevel.SUCCESS, category, f"Intrinsics of '{cam}' complete ({model})")

        extrinsics_path = calib_dir / "camera_extrinsics.json"
        per_frame = [k for k in features if k.startswith("observation.meta.") and
                     ("extrinsic" in k or "cali_mtx" in k)]
        if not extrinsics_path.exists() and (self.dataset_path / "meta" / "sensor_transforms.json").exists():
            self.add_result(ValidationLevel.SUCCESS, category,
                            "Mounting transforms provided in meta/sensor_transforms.json")
        elif extrinsics_path.exists():
            try:
                with open(extrinsics_path, encoding="utf-8") as f:
                    extrinsics = json.load(f)
                for cam, pose in extrinsics.items():
                    pose = pose.get("pose", pose) if isinstance(pose, dict) else pose
                    if not (isinstance(pose, list) and len(pose) == 7):
                        self.add_result(ValidationLevel.WARNING, category,
                                        f"Extrinsics of '{cam}' should be [tx_m, ty_m, tz_m, qx, qy, qz, qw]")
                    elif abs(np.linalg.norm(pose[3:]) - 1) > 0.01:
                        self.add_result(ValidationLevel.WARNING, category,
                                        f"Extrinsics of '{cam}': quaternion norm {np.linalg.norm(pose[3:]):.3f}, expected 1")
                self.add_result(ValidationLevel.SUCCESS, category,
                                f"Camera extrinsics provided for {len(extrinsics)} camera(s)")
            except (OSError, json.JSONDecodeError, AttributeError, TypeError) as e:
                self.add_result(ValidationLevel.WARNING, category, f"Unreadable camera_extrinsics.json: {e}")
        elif per_frame:
            self.add_result(ValidationLevel.SUCCESS, category, f"Per-frame camera extrinsics: {', '.join(per_frame)}")
        elif len(cameras) > 1:
            self.add_result(ValidationLevel.INFO, category,
                            "No camera extrinsics: consider meta/calibration/camera_extrinsics.json "
                            "(camera pose in the robot base frame)")

        descriptions = [p for pattern in ("*.urdf", "*.usd", "*.usda", "*.usdz", "*.xacro", "*dh*.json")
                        for p in (self.dataset_path / "meta").rglob(pattern)]
        if descriptions:
            self.add_result(ValidationLevel.SUCCESS, category,
                            f"Robot description found: {', '.join(p.name for p in descriptions[:3])}")
        else:
            self.add_result(ValidationLevel.INFO, category,
                            "No robot kinematic description (URDF, USD, DH parameters) under meta/; "
                            "the RFP asks for one where a robot is involved")

    def validate_state_action(self):
        """Commanded vs measured motion, names, quaternions, control source,
        mobile-base fields and command coverage."""
        import re

        category = "State & Action"
        features = self._info().get("features", {})
        names = {}
        for key in ("action", "observation.state"):
            if key not in features:
                continue
            names[key] = _feature_names(features[key])
            shape = features[key].get("shape", [])
            if not names[key]:
                self.add_result(ValidationLevel.WARNING, category,
                                f"'{key}' has no per-dimension names: document each dimension with units and frame")
            elif shape and int(np.prod(shape)) != len(names[key]):
                self.add_result(ValidationLevel.WARNING, category,
                                f"'{key}' has {len(names[key])} names for shape {shape}")
        if "action" not in features:
            return
        source_key = self._feature_alias("observation.meta.action_source", "action_source")
        velocity_key = self._feature_alias("observation.meta.base_velocity", "observation.velocity")
        wanted = ["action", "observation.state", source_key, velocity_key]
        df = self._frames([w for w in wanted if w])
        if "action" not in df.columns or not len(df):
            return
        action = self._stack(df["action"])
        if source_key and source_key != "observation.meta.action_source":
            self.add_result(ValidationLevel.INFO, category,
                            f"Control source stored as '{source_key}'; the Open-H name is 'observation.meta.action_source'")
        if velocity_key and velocity_key != "observation.meta.base_velocity":
            self.add_result(ValidationLevel.INFO, category,
                            f"Measured velocity stored as '{velocity_key}'; the Open-H name is 'observation.meta.base_velocity'")
        for key in ("action", "observation.state", velocity_key):
            if key and key in df.columns:
                values = self._stack(df[key])
                bad = ~np.isfinite(values)
                if bad.any():
                    rows = float(bad.any(axis=1).mean())
                    dims = [(names.get(key) or _feature_names(features.get(key)) or [str(i) for i in range(values.shape[1])])[i]
                            for i in np.flatnonzero(bad.any(axis=0))]
                    self.add_result(ValidationLevel.WARNING, category,
                                    f"'{key}' has NaN/Inf in {rows:.1%} of rows (dimensions: {', '.join(map(str, dims[:6]))})",
                                    "Fill or mark missing values explicitly; NaN breaks normalisation and training losses")

        if "observation.state" in df.columns:
            state = self._stack(df["observation.state"])
            if state.shape == action.shape and np.allclose(state, action, atol=1e-9):
                self.add_result(ValidationLevel.WARNING, category,
                                "'action' is identical to 'observation.state' on every row",
                                "Store the command as issued in 'action' and the measured state separately")
            for key, data in (("action", action), ("observation.state", state)):
                for q in self._quaternion_groups(names.get(key, [])):
                    norm = np.linalg.norm(data[:, q], axis=1)
                    bad = float((np.abs(norm - 1) > 0.01).mean())
                    if bad > 0.01:
                        self.add_result(ValidationLevel.WARNING, category,
                                        f"'{key}' quaternion {[names[key][i] for i in q]}: {bad:.1%} of rows not unit length")

        mobile = any(re.search(VELOCITY_NAME_RE, n.lower()) for n in names.get("action", []))
        if source_key and source_key in df.columns:
            raw = df[source_key]
            raw = raw.map(lambda v: v[0] if isinstance(v, (list, tuple, np.ndarray)) and len(v) else v)
            values, counts = np.unique(raw.astype(str), return_counts=True)
            shares = ", ".join(f"{v}: {c / counts.sum():.1%}" for v, c in zip(values, counts))
            self.add_result(ValidationLevel.SUCCESS, category, f"Per-frame control source present ({shares})")
        else:
            self.add_result(ValidationLevel.WARNING, category,
                            "No per-frame control source 'observation.meta.action_source' "
                            "(manual / autonomous / overridden)",
                            "Handovers and interventions inside an episode are among the most valuable moments")

        if not mobile:
            return
        # The IMU also counts when stored elsewhere (a feature named *imu*, or imu_* dimensions
        # of another feature such as observation.state), as in the venue-model check.
        imu_elsewhere = sorted(k for k, v in features.items()
                               if "imu" in k.lower() or any(str(n).lower().startswith("imu")
                                                            for n in _feature_names(v)))
        missing = [f"{k} ({v})" for k, v in self.MOBILE_RECOMMENDED_FEATURES.items()
                   if k not in features and not (k == "observation.meta.base_velocity" and velocity_key)
                   and not (k == "observation.meta.imu" and imu_elsewhere)]
        if imu_elsewhere and "observation.meta.imu" not in features:
            self.add_result(ValidationLevel.INFO, category,
                            f"IMU stored in '{imu_elsewhere[0]}'; the Open-H name is 'observation.meta.imu'")
        if missing:
            self.add_result(ValidationLevel.INFO, category,
                            "Mobile base: recommended per-frame fields missing: " + "; ".join(missing))
        columns = {axis: next((i for i, n in enumerate(names["action"]) if re.search(pattern, n.lower())), None)
                   for axis, pattern in (("forward", r"(^|_)(vx|v_x|linear_x|cmd_forward|forward)(_|$)"),
                                         ("lateral", r"(^|_)(vy|v_y|linear_y|cmd_lateral|lateral)(_|$)"),
                                         ("yaw", r"(^|_)(wz|w_z|angular_z|cmd_yaw|yaw_rate|yaw)(_|$)"))}
        zero = np.zeros(len(action))
        vx = action[:, columns["forward"]] if columns["forward"] is not None else zero
        vy = action[:, columns["lateral"]] if columns["lateral"] is not None else zero
        wz = action[:, columns["yaw"]] if columns["yaw"] is not None else zero
        lin, ang = 0.05, 0.05
        idle = (np.abs(vx) < lin) & (np.abs(vy) < lin) & (np.abs(wz) < ang)
        turn = ~idle & (np.abs(vx) < lin) & (np.abs(vy) < lin)
        lateral = ~idle & ~turn & (np.abs(vy) > np.abs(vx))
        forward = ~idle & ~turn & ~lateral & (vx > 0)
        reverse = ~idle & ~turn & ~lateral & (vx < 0)
        shares = {"idle": idle, "forward": forward, "reverse": reverse, "lateral": lateral, "turn in place": turn}
        text = ", ".join(f"{k} {v.mean():.1%}" for k, v in shares.items())
        level = ValidationLevel.WARNING if idle.mean() > 0.8 else ValidationLevel.INFO
        self.add_result(level, category, f"Command coverage (|v| < {lin} m/s, |w| < {ang} rad/s = idle): {text}",
                        "Rare manoeuvres (reversing, lateral, turning in place) limit what a model can learn")

        if velocity_key and velocity_key in df.columns:
            measured = self._stack(df[velocity_key])
            finite = np.isfinite(measured).all(axis=1) & np.isfinite(vx)
            if columns["forward"] is not None and finite.sum() > 10 and vx[finite].std() > 0 and measured[finite, 0].std() > 0:
                corr = float(np.corrcoef(vx[finite], measured[finite, 0])[0, 1])
                level = ValidationLevel.SUCCESS if corr > 0.3 else ValidationLevel.WARNING
                self.add_result(level, category,
                                f"Forward command vs measured forward velocity: correlation {corr:+.2f}",
                                None if corr > 0.3 else "Check signs, units and frames of action and base_velocity")
            fps = self._fps() or 1.0
            settle = round(fps)
            still = idle.copy()
            run = np.zeros(len(still), dtype=int)
            for i in range(len(still)):  # rows idle for at least one second
                run[i] = run[i - 1] + 1 if still[i] and i else int(still[i])
            settled = (run > settle) & finite
            if settled.sum() >= settle:
                speed = float(np.median(np.linalg.norm(measured[settled][:, :2], axis=1)))
                level = ValidationLevel.SUCCESS if speed < 0.05 else ValidationLevel.WARNING
                self.add_result(level, category,
                                f"Measured speed during zero commands (after 1 s): median {speed:.3f} m/s")

    @staticmethod
    def _quaternion_groups(names: List[str]) -> List[List[int]]:
        index = {n: i for i, n in enumerate(names)}
        groups = []
        for n in names:
            tokens = n.split("_")
            for t, token in enumerate(tokens):
                if token.lower() == "qx":
                    group = []
                    for c in ("qx", "qy", "qz", "qw"):
                        swapped = list(tokens)
                        swapped[t] = c
                        group.append(index.get("_".join(swapped)))
                    if None not in group:
                        groups.append(group)
        return groups

    def validate_privacy(self):
        """Anonymisation masks (recommendations, section 8)."""
        category = "Anonymization"
        features = self._info().get("features", {})
        masks_dir = self.dataset_path / "meta" / "anonymization"
        mask_files = [p for p in masks_dir.rglob("*") if p.is_file()] if masks_dir.is_dir() else []
        boxes = [k for k in features if "blur_regions" in k]
        readme = self.dataset_path / "meta" / "README.md"
        text = readme.read_text(encoding="utf-8", errors="ignore").lower() if readme.exists() else ""
        mentions = any(w in text for w in ("blur", "anonymi", "de-identif", "deidentif", "pixelat", "inpaint", "redact"))
        if mask_files:
            episodes = self._episodes()
            count = len(episodes) if episodes is not None else None
            self.add_result(ValidationLevel.SUCCESS, category,
                            f"Anonymization masks provided: {len(mask_files)} file(s) in meta/anonymization/"
                            + (f" for {count} episodes" if count else ""))
        elif boxes:
            self.add_result(ValidationLevel.INFO, category,
                            f"Anonymized regions given as boxes ({', '.join(boxes[:2])}), not pixel masks",
                            "Exact per-frame masks let users exclude changed pixels from training losses and metrics")
        elif mentions:
            self.add_result(ValidationLevel.WARNING, category,
                            "README mentions anonymization but no per-frame masks are shipped",
                            "Store a binary mask per frame and camera (e.g. meta/anonymization/<episode>.npz) "
                            "plus the method; otherwise models learn the blur as part of the scene")
        else:
            self.add_result(ValidationLevel.INFO, category,
                            "If any frames were anonymized, ship the per-frame masks (meta/anonymization/)")

    def validate_episode_structure(self):
        """Episode lengths, sub-task text, tiers, side files, template leftovers."""
        import re

        category = "Episodes & Documentation"
        features = self._info().get("features", {})
        episodes, fps = self._episodes(), self._fps()
        if episodes is not None and fps and "length" in episodes:
            durations = episodes["length"].to_numpy() / fps
            self.add_result(ValidationLevel.INFO, category,
                            f"{len(durations)} episodes, {durations.sum() / 3600:.2f} h, "
                            f"median {np.median(durations):.1f} s, longest {durations.max():.1f} s")
            if len(durations) >= 20 and np.median(durations) < 10:
                self.add_result(ValidationLevel.INFO, category,
                                "Most episodes are under 10 s: continuous runs with labelled sub-tasks "
                                "keep context that pre-cut clips lose")
        if "instruction.text" in features:
            self.add_result(ValidationLevel.SUCCESS, category, "Time-aligned sub-task text (instruction.text) present")
        else:
            self.add_result(ValidationLevel.INFO, category,
                            "No time-aligned sub-task text: consider 'instruction.text' (RFP: time-aligned narration)")
        readme = self.dataset_path / "meta" / "README.md"
        if readme.exists():
            text = readme.read_text(encoding="utf-8", errors="ignore")
            if not re.search(r"simulat|staged|real[- ]world|clinical", text, re.IGNORECASE):
                self.add_result(ValidationLevel.INFO, category,
                                "README does not state the collection tier (real world / staged / simulation)")
            leftovers = re.findall(r"\[(?:Dataset Name|Number|YYYY-MM-DD|Name1[^\]]*|Your [^\]]+|e\.g\.,[^\]]*)\]", text)
            if leftovers:
                self.add_result(ValidationLevel.WARNING, category,
                                f"README still contains {len(leftovers)} template placeholder(s), e.g. {leftovers[0]}")
        side = [d for d in ("raw", "scene", "anonymization") if (self.dataset_path / "meta" / d).is_dir()]
        if side:
            self.add_result(ValidationLevel.INFO, category, f"Side files present: meta/{', meta/'.join(side)}")

    # ------------------------------------------------------------------
    # Data tiers for building a 3D model of the venue (FIRST VERSION: draft,
    # derived from the Apian / Synnovis robot-dog recordings; to be agreed).
    #
    #   required     what a 3D reconstruction cannot be built without. Missing
    #                = WARNING (never ERROR: a dataset stays loadable and
    #                submittable, but cannot be used for the venue model).
    #   recommended  what makes the model metric, complete or trustworthy.
    #                Missing = INFO ("consider adding").
    #   optional     nice to have. Reported only with --verbose.
    #
    # Each row: (tier, key, what it is, why it matters). The detector for
    # each key is `_world_model_detectors` below; edit this table to change
    # the policy, not the detectors.
    # ------------------------------------------------------------------
    WORLD_MODEL_TIERS = [
        ("required", "rgb_video", "RGB video from at least one camera", "the visual content of the venue"),
        ("required", "pose", "per-frame sensor pose in one fixed world frame "
         "(x, y, z + quaternion, e.g. observation.pose, from SLAM / odometry)", "places every frame in the venue"),
        ("required", "intrinsics", "camera intrinsics per camera, incl. distortion model",
         "projecting pixels to rays; undistortion"),
        ("required", "extrinsics", "camera (and lidar) mounting transforms relative to the pose origin",
         "turns the sensor pose into a camera pose"),
        ("required", "geometry_map", "3D point-cloud map of the venue at meta/maps/<segment>/map_3d.{pcd,ply,las,laz,e57}, "
         "in the same world frame as the poses (one per floor / segment). It cannot be recovered reliably from "
         "video and poses alone: hospital corridors are textureless and glassy",
         "the static scene (walls, heights) is built from it; its per-frame render conditions the world model"),
        ("recommended", "map_2d", "2D occupancy map at meta/maps/<segment>/map_2d.png with map_2d.yaml or map_2d_metadata.json (resolution, origin)",
         "footprint of the static scene; navigation"),
        ("recommended", "raw_scans", "raw per-scan LiDAR point clouds with timestamps (about every 0.1 s) under meta/lidar_scans/",
         "locating moving people, which must not be baked into the static map"),
        ("recommended", "floor_segments", "meta/maps/segments.json: which pose frames belong to which map segment; elevator / unmappable stretches marked",
         "each floor has its own frame; frames without a usable pose get no conditioning"),
        ("recommended", "capture_timing", "measured per-frame capture times as the feature observation.meta.host_stamp_ns",
         "poses are interpolated to the true capture time; gaps are rejected"),
        ("recommended", "multi_view", "three or more cameras with overlapping coverage (e.g. front / back / left / right)",
         "full 360 degree coverage of each place visited"),
        ("recommended", "calibration_quality", "calibration with a stated source and error (measured, reprojection RMS)",
         "estimated-from-nominal-FOV intrinsics bias the geometry; the render must match the lens"),
        ("recommended", "imu", "IMU angular velocity and linear acceleration", "gravity direction, motion prior"),
        ("recommended", "velocity", "measured base velocity / odometry", "motion prior, command-to-motion check"),
        ("recommended", "anonymization", "blur / mask regions for people and screens (meta/anonymization or features)",
         "the venue is shared; faces must not enter the model"),
        ("optional", "people", "person annotations (masks, tracks or 3D boxes) under meta/people/", "static map vs. moving people"),
        ("optional", "scene_notes", "venue description / floor plan under meta/scene", "orientation, semantic labels"),
        ("optional", "language", "per-step or per-episode language (instruction.text, tasks)", "task-conditioned models"),
    ]

    def _world_model_detectors(self) -> Dict[str, Any]:
        features = self._info().get("features", {})
        meta = self.dataset_path / "meta"
        names = {k: [str(n).lower() for n in (v.get("names") or [])] for k, v in features.items()
                 if isinstance(v, dict) and isinstance(v.get("names"), list)}
        cams = [k for k, v in features.items() if k.startswith(self.RECOMMENDED_IMAGE_PREFIX)
                and isinstance(v, dict) and v.get("dtype") in ("video", "image")]

        def feature_like(*tokens):
            return [k for k in features if any(t in k.lower() for t in tokens)]

        def load(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                return {}

        pose = [k for k, v in features.items()
                if isinstance(v, dict) and "pose" in k.lower() and list(v.get("shape", [])) == [7]
                and "cali" not in k.lower() and "extrinsic" not in k.lower()]
        calib = load(meta / "camera_calibration.json").get("cameras", {})
        opencv_calib = meta / "calibration" / "camera_intrinsics.json"
        sensor_tf = meta / "sensor_transforms.json"
        # Layout (see README "Venue maps"):
        #   meta/maps/<segment>/map_3d.{pcd,ply,las,laz,e57}   3D map, one per floor / segment
        #   meta/maps/<segment>/map_2d.png (+ map_2d.yaml)      2D occupancy map, resolution in the yaml
        #   meta/maps/segments.json                             pose segments -> segment, unmappable ones marked
        #   meta/lidar_scans/                                   raw per-scan clouds with timestamps
        # Only the dataset root counts: it is what LeRobot loads and what is uploaded. Files found
        # beside the root (a session bundle: <bundle>/<root>, <bundle>/maps, ...) do not pass; they
        # are only named in the "Missing" line as a hint where to move them from.
        beside = self.dataset_path.resolve().parent

        def find(base, pattern, limit=3):
            hits = []
            if base.is_dir():
                for p in base.rglob(pattern):
                    if p.is_file():
                        hits.append(p)
                        if len(hits) >= limit:
                            break
            return sorted(hits)

        def search(directory, pattern, limit=3):
            return [str(p.relative_to(meta)) for p in find(meta / directory, pattern, limit)]

        def outside(directories, pattern):
            for directory in directories:
                hits = find(beside / directory, pattern, 1)
                if hits:
                    return "../" + str(hits[0].relative_to(beside))
            return None

        map_3d_names = ("map_3d.pcd", "map_3d.ply", "map_3d.las", "map_3d.laz", "map_3d.e57")
        geometry_files = [p for ext in map_3d_names for p in search("maps", ext)]
        maps_2d = search("maps", "map_2d.png")
        # resolution and origin of a 2D map: map_2d.yaml (ROS map_server) or a JSON next to it
        self._maps_2d_without_scale = [p for p in maps_2d if not any(
            (meta / p).with_name(n).exists()
            for n in ("map_2d.yaml", "map_2d.yml", "map_2d.json", "map_2d_metadata.json"))]
        self._beside_root = {
            "geometry_map": next((h for h in (outside(["maps"], n) for n in map_3d_names) if h), None),
            "map_2d": outside(["maps"], "map_2d.png"),
            "raw_scans": outside(["lidar_scans", "lidar_sidecar"], "*"),
            "floor_segments": outside(["maps", "lidar_poses"], "segments.json"),
            "people": outside(["people"], "*"),
        }
        imu = feature_like("imu") or [k for k, n in names.items() if any(x.startswith("imu") for x in n)]
        measured = [c for c, v in calib.items() if isinstance(v, dict)
                    and (v.get("confidence") == "measured" or v.get("calibration_rms_px") is not None)]
        # intrinsics provided in Open-H format also count as measured when they carry an error field
        return {
            "rgb_video": cams or None,
            "pose": pose or None,
            "intrinsics": ([str(opencv_calib.relative_to(self.dataset_path))] if opencv_calib.exists()
                           else ["meta/camera_calibration.json"] if calib else None),
            "extrinsics": (["meta/sensor_transforms.json"] if sensor_tf.exists()
                           else ["meta/calibration/camera_extrinsics.json"]
                           if (meta / "calibration" / "camera_extrinsics.json").exists()
                           else feature_like("extrinsic", "cali_mtx") or None),
            "multi_view": cams if len(cams) >= 3 else None,
            "calibration_quality": measured or None,
            "geometry_map": geometry_files[:3] or None,
            "map_2d": maps_2d or None,
            "raw_scans": (search("lidar_scans", "*", 1)
                          or feature_like("lidar_scan", "pointcloud", "point_cloud") or None),
            "floor_segments": ["meta/maps/segments.json"] if (meta / "maps" / "segments.json").is_file() else None,
            "capture_timing": feature_like("host_stamp_ns") or None,
            "people": search("people", "*", 1) or None,
            "imu": imu or None,
            "velocity": feature_like("velocity", "odometry", "base_velocity") or None,
            "anonymization": (feature_like("blur_region", "mask") or
                              (["meta/anonymization"] if (meta / "anonymization").is_dir() else None)),
            "scene_notes": ["meta/scene"] if (meta / "scene").is_dir() else None,
            "language": feature_like("instruction") or (["tasks"] if (meta / "tasks.parquet").exists() else None),
        }

    # A session whose pose stays within these of its mean carries no venue
    # information (the reference pipeline skips such sessions).
    STATIONARY_POSITION_M = 0.10
    STATIONARY_ANGLE_DEG = 2.0

    def _check_pose_motion(self, category: str, pose_features):
        """Quality: finite poses, unit quaternions, and the robot actually moved."""
        if not pose_features:
            return
        import pandas as pd

        files = sorted((self.dataset_path / "data").rglob("*.parquet"))
        if not files:
            return
        col = pose_features[0]
        arrays = []
        for f in files:
            try:
                arrays.append(np.stack(pd.read_parquet(f, columns=[col])[col].to_numpy()).astype(float))
            except Exception:
                return
        pose = np.concatenate(arrays)
        finite = np.isfinite(pose).all(axis=1)
        if not finite.all():
            self.add_result(ValidationLevel.INFO, category,
                            f"{(~finite).mean():.1%} of frames have no finite pose (fine for e.g. elevator "
                            "stretches, but they cannot be used for the venue model)")
        pose = pose[finite]
        if len(pose) < 2:
            self.add_result(ValidationLevel.WARNING, category, f"'{col}' has no usable poses")
            return
        norms = np.linalg.norm(pose[:, 3:], axis=1)
        if np.abs(norms - 1).max() > 0.01:
            self.add_result(ValidationLevel.WARNING, category,
                            f"'{col}' quaternions are not unit length (max deviation {np.abs(norms - 1).max():.3f})")
        mean_q = pose[:, 3:].mean(axis=0)
        mean_q /= max(np.linalg.norm(mean_q), 1e-9)
        angle = np.degrees(2 * np.arccos(np.clip(np.abs(pose[:, 3:] @ mean_q), 0, 1)))
        spread = np.linalg.norm(pose[:, :3] - np.median(pose[:, :3], axis=0), axis=1).max()
        if spread <= self.STATIONARY_POSITION_M and angle.max() <= self.STATIONARY_ANGLE_DEG:
            self.add_result(ValidationLevel.WARNING, category,
                            f"The robot never moved (position within {spread:.2f} m, orientation within "
                            f"{angle.max():.1f} deg): no venue information in this dataset")
        else:
            self.add_result(ValidationLevel.SUCCESS, category,
                            f"Pose covers {spread:.1f} m around the median position")

    def validate_world_model_inputs(self):
        """Tiered completeness check: is the data enough to build a 3D model of the venue?"""
        category = "Venue model data"
        found = self._world_model_detectors()
        missing = {"required": [], "recommended": [], "optional": []}
        for tier, key, what, why in self.WORLD_MODEL_TIERS:
            hit = found.get(key)
            if hit:
                self.add_result(ValidationLevel.SUCCESS, category, f"[{tier}] {what}: {', '.join(hit[:4])}")
                continue
            missing[tier].append(key)
            level = {"required": ValidationLevel.WARNING, "recommended": ValidationLevel.INFO,
                     "optional": ValidationLevel.SUCCESS}[tier]
            if tier == "optional" and not self.verbose:
                continue
            hint = self._beside_root.get(key)
            self.add_result(level, category,
                            f"Missing [{tier}]: {what}" if tier != "optional" else f"Not provided [optional]: {what}",
                            f"Why it matters: {why}"
                            + (f". Found beside the dataset root ({hint}): that does not count, the files must "
                               "be inside the root at the path named above" if hint else ""))
        if self._maps_2d_without_scale:
            self.add_result(ValidationLevel.INFO, category,
                            "2D map without resolution and origin: " + ", ".join(self._maps_2d_without_scale),
                            "Add map_2d.yaml (or map_2d_metadata.json) next to map_2d.png with the resolution "
                            "in m per pixel and the origin; without them the map cannot be placed in the pose frame")
        self._check_pose_motion(category, found.get("pose"))
        total = {t: sum(1 for r in self.WORLD_MODEL_TIERS if r[0] == t) for t in missing}
        summary = ", ".join(f"{t}: {total[t] - len(missing[t])}/{total[t]}" for t in ("required", "recommended", "optional"))
        verdict = "usable for a venue model" if not missing["required"] else \
            "NOT yet usable for a venue model (missing " + ", ".join(missing["required"]) + ")"
        self.add_result(ValidationLevel.INFO, category, f"Venue-model coverage ({summary}): {verdict}")

    def run_validation(self) -> ValidationReport:
        """Run all validation checks"""
        print(f"\n{'='*60}")
        print("Open-H Dataset Validation")
        print(f"Dataset Path: {self.dataset_path}")
        print(f"{'='*60}\n")

        # Run all validation checks
        print("🔍 Validating directory structure...")
        self.validate_directory_structure()

        print("📁 Validating metadata files...")
        self.validate_metadata_files()

        print("📊 Validating dataset info...")
        self.validate_info_json()

        print("🎬 Validating video files...")
        self.validate_video_files()

        print("📝 Validating episodes...")
        self.validate_episodes()

        print("🕐 Validating timestamps...")
        self.validate_timestamps()

        print("⏱️ Validating synchronization...")
        self.validate_data_synchronization()

        checks = [
            ("🕰️ Validating capture clocks...", self.validate_capture_clocks),
            ("📷 Validating calibration...", self.validate_calibration),
            ("🎮 Validating state and action...", self.validate_state_action),
            ("🕶️ Validating anonymization...", self.validate_privacy),
            ("🏥 Checking venue-model data tiers...", self.validate_world_model_inputs),
            ("🗂️ Validating episodes and documentation...", self.validate_episode_structure),
            ("🎞️ Measuring video-command lag (decodes video; may take minutes)...",
             self.validate_video_command_sync),
        ]
        for label, check in checks:
            print(label)
            try:
                check()
            except Exception as e:  # one failing check must not stop the others
                self.add_result(
                    ValidationLevel.WARNING,
                    "Validator",
                    f"{check.__name__} could not run: {type(e).__name__}: {e}",
                )

        print("🤖 Validating LeRobot compatibility...")
        self.validate_lerobot_compatibility()

        return self.report

    def print_summary(self):
        """Print validation summary"""
        print(f"\n{'='*60}")
        print("VALIDATION SUMMARY")
        print(f"{'='*60}")

        # Count results by level
        print("\n📊 Results Overview:")
        print(f"  ✅ Success: {self.report.success_count}")
        print(f"  ℹ️  Info: {self.report.info_count}")
        print(f"  ⚠️  Warnings: {self.report.warning_count}")
        print(f"  ❌ Errors: {self.report.error_count}")

        # Group results by category
        categories = {}
        for result in self.report.results:
            if result.category not in categories:
                categories[result.category] = []
            categories[result.category].append(result)

        # Print errors and warnings by category
        if self.report.error_count > 0:
            print("\n🚨 Critical Issues (Must Fix):")
            for category, results in categories.items():
                errors = [r for r in results if r.level == ValidationLevel.ERROR]
                if errors:
                    print(f"\n  {category}:")
                    for error in errors:
                        print(f"    • {error.message}")
                        if error.details:
                            print(f"      → {error.details}")

        if self.report.warning_count > 0:
            print("\n⚠️  Recommendations (Should Fix):")
            for category, results in categories.items():
                warnings = [r for r in results if r.level == ValidationLevel.WARNING]
                if warnings:
                    print(f"\n  {category}:")
                    for warning in warnings:
                        print(f"    • {warning.message}")
                        if warning.details:
                            print(f"      → {warning.details}")

        # Final verdict
        print(f"\n{'='*60}")
        print("FINAL VERDICT")
        print(f"{'='*60}")

        if self.report.is_compliant:
            print("\n✅ Dataset is Open-H Initiative READY!")
            print(
                "   The dataset meets all requirements for the Open-H data collection initiative."
            )
            if self.report.warning_count > 0:
                print(
                    f"   Consider addressing {self.report.warning_count} warning(s) for best practices."
                )
        else:
            print("\n❌ Dataset is NOT Open-H Initiative ready.")
            print(
                f"   {self.report.error_count} critical issue(s) must be fixed before the dataset"
            )
            print("   can be considered compliant with Open-H requirements.")
            print(
                "\n   Please address the errors listed above and run validation again."
            )

        print(f"\n{'='*60}\n")


def main():
    """Main entry point for the validation script"""
    parser = argparse.ArgumentParser(
        description="Validate LeRobot datasets for Open-H Initiative compliance (LOCAL validation only)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
This tool performs LOCAL validation only and does not require internet access.
Run this as a final check before uploading your dataset to HuggingFace.

Examples:
  # Validate local dataset directory
  python scripts/validation/validate_dataset_submission.py /path/to/dataset

  # Enable verbose output for detailed results
  python scripts/validation/validate_dataset_submission.py /path/to/dataset --verbose
        """,
    )

    # Dataset path argument
    parser.add_argument(
        "dataset_path", type=Path, help="Path to the local LeRobot dataset directory"
    )

    # Options
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output showing all validation results",
    )

    def band(text: str) -> tuple:
        low, high = (float(v) for v in text.split(","))
        return (low, high)

    sync = parser.add_argument_group(
        "video-command lag check",
        "Measures the offset between image motion and command motion by decoding the video. "
        "Default bands span recordings known to be in step; systems with another "
        "known delay may set their own.",
    )
    sync.add_argument("--skip-sync-check", action="store_true",
                      help="Do not measure the video-command lag (no video decoding)")
    sync.add_argument("--skip-jaw-check", action="store_true",
                      help="Do not measure the image response around gripper commands")
    sync.add_argument("--lag-camera", default=None,
                      help="Camera feature to measure on (default: first video feature)")
    sync.add_argument("--lag-max-segments", type=int, default=300,
                      help="At most this many segments are decoded, spread evenly (default 300)")
    sync.add_argument("--jaw-max-events", type=int, default=200,
                      help="At most this many gripper events per kind are decoded (default 200)")
    sync.add_argument("--lag-median-pass", type=band, default=LAG_MEDIAN_PASS, metavar="LOW,HIGH",
                      help=f"Pass band of the median lag in s (default {LAG_MEDIAN_PASS[0]},{LAG_MEDIAN_PASS[1]})")
    sync.add_argument("--lag-median-warn", type=band, default=LAG_MEDIAN_WARN, metavar="LOW,HIGH",
                      help=f"Warn band of the median lag in s (default {LAG_MEDIAN_WARN[0]},{LAG_MEDIAN_WARN[1]})")
    sync.add_argument("--lag-segment-band", type=band, default=LAG_SEGMENT_BAND, metavar="LOW,HIGH",
                      help=f"Band for single clear segments in s (default {LAG_SEGMENT_BAND[0]},{LAG_SEGMENT_BAND[1]})")
    sync.add_argument("--lag-json", type=Path, default=None,
                      help="Write every lag reading to this JSON file")

    args = parser.parse_args()

    try:
        # Create and run validator
        validator = OpenHDatasetValidator(
            dataset_path=args.dataset_path,
            verbose=args.verbose,
            sync_options={
                "enabled": not args.skip_sync_check,
                "jaw": not args.skip_jaw_check,
                "camera": args.lag_camera,
                "max_segments": args.lag_max_segments,
                "jaw_max_events": args.jaw_max_events,
                "median_pass": args.lag_median_pass,
                "median_warn": args.lag_median_warn,
                "segment_band": args.lag_segment_band,
                "json_out": args.lag_json,
            },
        )

        # Run validation
        report = validator.run_validation()

        # Print summary
        validator.print_summary()

        # Exit with appropriate code
        sys.exit(0 if report.is_compliant else 1)

    except Exception as e:
        print(f"\n❌ Validation failed with error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
