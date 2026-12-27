"""Analytic front elevation of a two-tone travel flask for the offline tutorial."""

import numpy as np
from PIL import Image


def flask():
    # Radius along the axis, in millimeters from the lid to the base.
    profile = [
        (0, 23),
        (1, 27),
        (3, 29),
        (6, 30),
        (11, 30),
        (12, 29),
        (13, 30),
        (31, 30),
        (33, 29),
        (34, 26),
        (36, 26),
        (37, 28),
        (40, 28),
        (41, 26),
        (48, 26),
        (51, 27),
        (58, 34),
        (63, 37),
        (68, 38),
        (81, 38),
        (82, 37),
        (84, 38),
        (177, 38),
        (181, 37),
        (184, 38),
        (195, 38),
        (199, 37),
        (202, 34),
        (203, 31),
    ]
    y, x = np.mgrid[-18:222:0.5, -84:84:0.5]
    r = np.interp(y, *zip(*profile))
    mask = (y >= 0) & (y <= 203) & (abs(x) <= r)
    pixels = np.zeros((*mask.shape, 4), dtype=np.uint8)
    for end, color in [
        (204, [33, 39, 44]),
        (182, [224, 86, 28]),
        (52, [167, 176, 180]),
        (41, [204, 206, 204]),
        (37, [17, 24, 29]),
        (34, [38, 44, 50]),
        (13, [22, 27, 32]),
        (11, [42, 48, 52]),
    ]:
        pixels[y < end, :3] = color
    pixels[..., 3] = mask * 255
    return Image.fromarray(pixels)


def bracket(view):
    """Three consistent projections of a mounting bracket with two pairs of holes."""
    y, x = np.mgrid[-6:96:0.5, -76:76:0.5]
    z, u = np.mgrid[-6:114:0.5, -76:76:0.5]
    v, depth = np.mgrid[-6:96:0.5, -6:114:0.5]
    height = 90 - v
    front = (abs(x) < 70) & (y >= 0) & (y < 90)
    front &= (abs(x) - 42) ** 2 + (y - 25) ** 2 > 10**2
    front &= abs(x) < 60 + y
    top = (abs(u) < 70) & (z >= 0) & (z < 108)
    top &= (abs(u) - 42) ** 2 + (z - 78) ** 2 > 10**2
    top &= abs(u) < 60 + (108 - z)
    right = (depth >= 0) & (depth < 108) & (height > 0) & (height <= 90)
    right &= (depth < 14) | (height <= 14) | (depth + height < 40)
    mask = {"front": front, "right": right[:, ::-1], "top": top}[view]
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[mask] = [64, 82, 103, 255]
    return Image.fromarray(rgba)
