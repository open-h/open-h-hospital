"""Synthetic LeRobot v3.0 datasets with a known video-command lag, for testing
validate_formatting.py. The image shows a disk that follows the left hand
controller (x, y) with a delay of `lag` seconds; its radius follows the left
jaw command with the same delay.

Usage: python make_dataset.py OUT LAG_S [--drift] [--episodes N] [--seconds S]
  --drift: the lag runs linearly from -0.3 s to +0.3 s over the episodes.
"""
import argparse
import json
from pathlib import Path

import av
import numpy as np
import pandas as pd

FPS, W, H = 60, 320, 180
A_NAMES = ["x_left", "y_left", "z_left", "x_right", "y_right", "z_right",
           "gripper_left", "gripper_right", "clutch_left", "clutch_right"]
S_NAMES = [f"s{i}" for i in range(16)] + ["engaged_left", "engaged_right"]
CAM = "observation.images.main"


def smooth_walk(rng, n, scale):
    steps = rng.normal(0, 1, n) * (rng.random(n) < 0.6)  # bursts with pauses
    walk = np.cumsum(np.convolve(steps, np.ones(15) / 15, mode="same"))
    return scale * (walk - walk.min()) / (np.ptp(walk) + 1e-9)


def jaw_track(rng, n):
    jaw, value, i = np.zeros(n), 0.0, 0
    while i < n:
        hold = int(rng.uniform(0.9, 1.8) * FPS)
        jaw[i:i + hold] = value
        i += hold
        ramp = 3
        new = 1.0 - value
        jaw[i:i + ramp] = np.linspace(value, new, ramp + 1)[1:][: max(0, min(ramp, n - i))]
        i += ramp
        value = new
    return jaw


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("lag", type=float)
    p.add_argument("--drift", action="store_true")
    p.add_argument("--episodes", type=int, default=8)
    p.add_argument("--seconds", type=float, default=70)
    args = p.parse_args()
    rng = np.random.default_rng(1)
    out = args.out
    for d in ("data/chunk-000", "meta/episodes/chunk-000", f"videos/{CAM}/chunk-000"):
        (out / d).mkdir(parents=True, exist_ok=True)

    yy, xx = np.mgrid[0:H, 0:W]
    background = (rng.random((H, W)) * 60 + 40).astype(np.float32)
    container = av.open(str(out / f"videos/{CAM}/chunk-000/file-000.mp4"), "w")
    stream = container.add_stream("libx264", rate=FPS)
    stream.width, stream.height, stream.pix_fmt = W, H, "yuv420p"
    stream.options = {"crf": "18", "g": "60"}

    rows, episodes, t_video, index = [], [], 0.0, 0
    for ep in range(args.episodes):
        n = int(args.seconds * FPS)
        lag = args.lag if not args.drift else -0.3 + 0.6 * ep / max(1, args.episodes - 1)
        shift = int(round(lag * FPS))
        hx, hy = smooth_walk(rng, n, 0.2), smooth_walk(rng, n, 0.12)
        jaw = jaw_track(rng, n)
        for r in range(n):
            src = min(max(r - shift, 0), n - 1)  # image shows the command `shift` rows earlier
            cx = 40 + hx[src] / 0.2 * (W - 80)
            cy = 30 + hy[src] / 0.12 * (H - 60)
            radius = 10 + 8 * jaw[src]
            img = background.copy()
            img[(xx - cx) ** 2 + (yy - cy) ** 2 < radius ** 2] = 230
            img += rng.normal(0, 1.5, img.shape)
            frame = av.VideoFrame.from_ndarray(np.clip(img, 0, 255).astype(np.uint8), format="gray")
            for packet in stream.encode(frame.reformat(format="yuv420p")):
                container.mux(packet)
        stamp0 = 1_765_000_000_000_000_000 + ep * 10**11
        for r in range(n):
            action = [hx[r], hy[r], 0.0, 0.0, 0.0, 0.0, jaw[r], 0.0, 0.0, 0.0]
            state = [0.0] * 16 + [1.0, 1.0]
            host = stamp0 + int(r * 1e9 / FPS)
            rows.append({"action": np.array(action, np.float32), "observation.state": np.array(state, np.float32),
                         "timestamp": np.float32(r / FPS), "frame_index": r, "episode_index": ep,
                         "index": index, "task_index": 0,
                         "observation.meta.host_stamp_ns": np.int64(host),
                         "observation.meta.kinematics_stamp_ns": np.int64(host + 2_000_000)})
            index += 1
        episodes.append({"episode_index": ep, "length": n, "tasks": ["follow the disk"],
                         "data/chunk_index": 0, "data/file_index": 0,
                         "dataset_from_index": index - n, "dataset_to_index": index,
                         f"videos/{CAM}/chunk_index": 0, f"videos/{CAM}/file_index": 0,
                         f"videos/{CAM}/from_timestamp": t_video, f"videos/{CAM}/to_timestamp": t_video + n / FPS})
        t_video += n / FPS
    for packet in stream.encode():
        container.mux(packet)
    container.close()

    pd.DataFrame(rows).to_parquet(out / "data/chunk-000/file-000.parquet")
    pd.DataFrame(episodes).to_parquet(out / "meta/episodes/chunk-000/file-000.parquet")
    pd.DataFrame({"task_index": [0]}, index=pd.Index(["follow the disk"], name="task")).to_parquet(out / "meta/tasks.parquet")
    (out / "meta/stats.json").write_text("{}")
    info = {
        "codebase_version": "v3.0", "robot_type": "synthetic", "fps": FPS,
        "total_episodes": args.episodes, "total_frames": index, "chunks_size": 1000,
        "data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet",
        "video_path": "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4",
        "splits": {"train": f"0:{args.episodes - 2}", "val": f"{args.episodes - 2}:{args.episodes - 1}",
                   "test": f"{args.episodes - 1}:{args.episodes}"},
        "features": {
            CAM: {"dtype": "video", "shape": [H, W, 3], "names": ["height", "width", "channels"]},
            "action": {"dtype": "float32", "shape": [len(A_NAMES)], "names": A_NAMES},
            "observation.state": {"dtype": "float32", "shape": [len(S_NAMES)], "names": S_NAMES},
            "observation.meta.host_stamp_ns": {"dtype": "int64", "shape": [1]},
            "observation.meta.kinematics_stamp_ns": {"dtype": "int64", "shape": [1]},
            "timestamp": {"dtype": "float32", "shape": [1]}, "frame_index": {"dtype": "int64", "shape": [1]},
            "episode_index": {"dtype": "int64", "shape": [1]}, "index": {"dtype": "int64", "shape": [1]},
            "task_index": {"dtype": "int64", "shape": [1]},
        },
    }
    (out / "meta/info.json").write_text(json.dumps(info, indent=1))
    (out / "meta/README.md").write_text("# Synthetic\n\nStaged table-top data. Synchronization: one host clock.\n")
    print(out, "lag", "drift" if args.drift else args.lag, "rows", index)


if __name__ == "__main__":
    main()
