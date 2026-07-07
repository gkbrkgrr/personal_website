import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from metpy.plots import SkewT


def build_normalizer(tmin, tmax, pmin, pmax, rotation):
    fig = plt.figure(figsize=(10, 10), dpi=100)
    skew = SkewT(fig, rotation=rotation)
    fig.subplots_adjust(0, 0, 1, 1)
    skew.ax.set_xlim(tmin, tmax)
    skew.ax.set_ylim(pmax, pmin)
    fig.canvas.draw()

    bbox = skew.ax.bbox

    def transform(points_t_p):
        if not isinstance(points_t_p, np.ndarray):
            points_t_p = np.asarray(points_t_p, dtype=float)
        display = skew.ax.transData.transform(points_t_p)
        x_norm = (display[:, 0] - bbox.x0) / bbox.width
        y_norm = (display[:, 1] - bbox.y0) / bbox.height
        return np.column_stack([x_norm, y_norm])

    return transform, fig, skew


def clip_to_unit_square(coords):
    if len(coords) < 1:
        return []

    coords = np.asarray(coords, dtype=float)
    segments = []
    current = []

    inside = lambda x, y: 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0

    prev = coords[0]
    prev_in = inside(prev[0], prev[1])

    if prev_in:
        current.append(prev.tolist())

    for i in range(1, len(coords)):
        curr = coords[i]
        curr_in = inside(curr[0], curr[1])

        if prev_in and curr_in:
            current.append(curr.tolist())
        elif prev_in and not curr_in:
            exit_pt = _boundary_intersection(prev, curr)
            if exit_pt is not None:
                current.append(exit_pt)
            if len(current) >= 2:
                segments.append(current)
            current = []
        elif not prev_in and curr_in:
            entry_pt = _boundary_intersection(prev, curr)
            if entry_pt is not None:
                current.append(entry_pt)
            current.append(curr.tolist())

        prev = curr
        prev_in = curr_in

    if len(current) >= 2:
        segments.append(current)

    return segments


def _boundary_intersection(p1, p2):
    x1, y1 = p1[0], p1[1]
    x2, y2 = p2[0], p2[1]
    dx = x2 - x1
    dy = y2 - y1

    best = None
    best_dist = float("inf")

    for edge_x, axis in [(0.0, "x"), (1.0, "x"), (0.0, "y"), (1.0, "y")]:
        if axis == "x":
            if abs(dx) < 1e-12:
                continue
            t = (edge_x - x1) / dx
            if t < 0.0 or t > 1.0:
                continue
            y_inter = y1 + t * dy
            if 0.0 - 1e-9 <= y_inter <= 1.0 + 1e-9:
                y_inter = max(0.0, min(1.0, y_inter))
                edge = (edge_x, y_inter)
        else:
            if abs(dy) < 1e-12:
                continue
            t = (edge_x - y1) / dy
            if t < 0.0 or t > 1.0:
                continue
            x_inter = x1 + t * dx
            if 0.0 - 1e-9 <= x_inter <= 1.0 + 1e-9:
                x_inter = max(0.0, min(1.0, x_inter))
                edge = (x_inter, edge_x)

        dist = (edge[0] - x1) ** 2 + (edge[1] - y1) ** 2
        if dist < best_dist:
            best_dist = dist
            best = edge

    if best is not None:
        return [round(best[0], 10), round(best[1], 10)]
    return None
