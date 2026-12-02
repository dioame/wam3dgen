"""Detect 2D body joints on a front render with MediaPipe Pose.

Runs in its own throwaway environment (mediapipe pins an old protobuf that the
main project must not downgrade to):

    uv run --no-project --python 3.11 --with mediapipe==0.10.14 \
        python -I pose_detect.py front.png keypoints.json

Writes {"joints": {name: [x_px, y_px, visibility]}, "size": [w, h]}, or
{"joints": {}} when no body is found. Must stay standalone (no project imports).
"""

import json
import sys

import mediapipe as mp
import numpy as np
from PIL import Image

NAMES = {
    0: "nose",
    11: "shoulder.L",
    12: "shoulder.R",
    13: "elbow.L",
    14: "elbow.R",
    15: "wrist.L",
    16: "wrist.R",
    23: "hip.L",
    24: "hip.R",
    25: "knee.L",
    26: "knee.R",
    27: "ankle.L",
    28: "ankle.R",
    31: "toe.L",
    32: "toe.R",
}


def main(src, dst):
    img = np.asarray(Image.open(src).convert("RGB"))
    h, w = img.shape[:2]
    best = None
    # Model complexity 2 is the most accurate; try a lower detection threshold
    # if the stylised character isn't found at first.
    for conf in (0.5, 0.3, 0.15):
        with mp.solutions.pose.Pose(static_image_mode=True, model_complexity=2, min_detection_confidence=conf) as pose:
            res = pose.process(img)
        if res.pose_landmarks:
            best = res.pose_landmarks.landmark
            break
    joints = {}
    if best is not None:
        for i, n in NAMES.items():
            lm = best[i]
            joints[n] = [lm.x * w, lm.y * h, float(lm.visibility)]
    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"joints": joints, "size": [w, h]}, f, indent=2)
    print(f"[wam3dgen] pose: {len(joints)} joints" if joints else "[wam3dgen] pose: no body found")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
