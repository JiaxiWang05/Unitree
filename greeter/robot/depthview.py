"""The head D435i's depth picture for the live view, with what the talk-spot detector makes of it.

Colour = distance (red near, blue far; black = no reading). White outline = the talk spot on the floor.
Green = the points that count: on the spot and 5 cm to 1.2 m above the floor.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from greeter.robot.depth_spot import CameraPose, DepthSpotDetector

NEAR_M, FAR_M = 0.4, 3.5


def project(det: DepthSpotDetector, fwd: float, left: float, up: float = 0.0):
    """Ground point (metres) -> pixel, or None behind the camera. The inverse of ``ground_points``."""
    pose: CameraPose = det.pose
    c, s = math.cos(math.radians(pose.pitch_deg)), math.sin(math.radians(pose.pitch_deg))
    a, b = fwd - pose.forward_m, pose.height_m - up
    z, y, x = a * c + b * s, b * c - a * s, pose.lateral_m - left
    if z <= 0.05:
        return None
    return det.intr.fx * x / z + det.intr.ppx, det.intr.fy * y / z + det.intr.ppy


def draw_depth(depth: np.ndarray, det: DepthSpotDetector, width: int = 480) -> np.ndarray:
    intr, cfg, pose = det.intr, det.cfg, det.pose
    step = max(1, intr.width // width)
    z = depth[::step, ::step].astype(np.float32) * intr.depth_scale
    v, u = np.mgrid[0:intr.height:step, 0:intr.width:step].astype(np.float32)
    x, y = (u - intr.ppx) / intr.fx * z, (v - intr.ppy) / intr.fy * z
    c, s = math.cos(math.radians(pose.pitch_deg)), math.sin(math.radians(pose.pitch_deg))
    fwd, left = z * c - y * s + pose.forward_m, pose.lateral_m - x
    h = det.floor.height(fwd, left, pose.height_m - z * s - y * c)
    level = np.clip((FAR_M - z) / (FAR_M - NEAR_M), 0.0, 1.0)
    img = cv2.applyColorMap((level * 255).astype(np.uint8), cv2.COLORMAP_JET)
    img = (img * 0.75).astype(np.uint8)
    img[z <= 0.15] = 0
    counts = ((z > 0.15) & (h >= cfg.low) & (h <= cfg.high) & (fwd >= cfg.near) & (fwd <= cfg.far) & (np.abs(left) <= cfg.half_width))
    img[counts] = (80, 255, 80)
    corners = [project(det, f, l) for f, l in ((cfg.near, cfg.half_width), (cfg.far, cfg.half_width),
                                                (cfg.far, -cfg.half_width), (cfg.near, -cfg.half_width))]
    if all(p is not None for p in corners):
        cv2.polylines(img, [np.array([[int(p[0] / step), int(p[1] / step)] for p in corners], np.int32)], True, (255, 255, 255), 2, cv2.LINE_AA)
    return img
