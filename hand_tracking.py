"""Local, real-time hand tracking: count extended fingers (0-5) from a webcam frame.

Hand cricket calls for 0-6, but a single hand only offers five fingers.
For 6 we treat a full open hand held twice in a row within one gesture window
as out of scope for the MVP -- we cap at 0-5 and note it in the README.
Deterministic landmark geometry, no model in the loop for this step.
"""

import os
from dataclasses import dataclass

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

_MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "hand_landmarker.task")

# Landmark indices for each fingertip and the joint two below it,
# used to decide "extended" vs "curled" per finger.
_FINGER_TIPS = [8, 12, 16, 20]  # index, middle, ring, pinky
_FINGER_PIPS = [6, 10, 14, 18]
_THUMB_TIP = 4
_THUMB_IP = 3


@dataclass
class HandReading:
    count: int | None  # None when no hand is visible
    landmarks: object | None  # raw mediapipe landmarks, for drawing


class HandTracker:
    def __init__(self) -> None:
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(
                model_asset_path=_MODEL_PATH,
                delegate=BaseOptions.Delegate.CPU,
            ),
            running_mode=vision.RunningMode.IMAGE,
            num_hands=1,
            # Was 0.6/0.6 -- logs showed mostly-None detection with only rare
            # single-frame flickers, consistent with the threshold being too
            # strict for real-world lighting/distance. Testing MediaPipe's own
            # default (0.5) as the one variable change, per systematic-debugging.
            min_hand_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)

    def read(self, frame_bgr) -> HandReading:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self._landmarker.detect(mp_image)
        if not result.hand_landmarks:
            return HandReading(count=None, landmarks=None)

        lm = result.hand_landmarks[0]  # list of NormalizedLandmark, 21 points

        extended = 0
        for tip, pip in zip(_FINGER_TIPS, _FINGER_PIPS):
            if lm[tip].y < lm[pip].y:  # tip above pip = finger up
                extended += 1

        # Thumb: compare x, not y, since it extends sideways.
        # Handedness-agnostic heuristic: compare distance from tip to wrist
        # against distance from IP joint to wrist.
        wrist = lm[0]
        tip_dist = (lm[_THUMB_TIP].x - wrist.x) ** 2 + (lm[_THUMB_TIP].y - wrist.y) ** 2
        ip_dist = (lm[_THUMB_IP].x - wrist.x) ** 2 + (lm[_THUMB_IP].y - wrist.y) ** 2
        if tip_dist > ip_dist * 1.2:
            extended += 1

        return HandReading(count=extended, landmarks=lm)

    def close(self) -> None:
        self._landmarker.close()
