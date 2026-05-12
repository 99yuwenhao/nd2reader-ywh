"""Image utilities: compression, resize, progress display."""

import sys
import time

import numpy as np


def compress_image(img, min_val=None, max_val=None, target_height=None):
    """Convert uint16 image to uint8 with optional resize.

    Args:
        img: 2D numpy array (typically uint16).
        min_val: Lower bound for scaling. If None, uses img.min().
        max_val: Upper bound for scaling. If None, uses img.max().
        target_height: If set, resize image height to this value (preserves aspect ratio).

    Returns:
        uint8 numpy array.
    """
    vmin = min_val if min_val is not None else float(img.min())
    vmax = max_val if max_val is not None else float(img.max())
    if vmax <= vmin:
        vmax = vmin + 1
    scaled = (img.astype(np.float64) - vmin) / (vmax - vmin)
    scaled = np.clip(scaled, 0, 1)
    result = (scaled * 255).astype(np.uint8)

    if target_height is not None:
        h, w = result.shape[:2]
        ratio = target_height / h
        from math import floor
        new_w = int(w * ratio)
        new_h = target_height
        # nearest-neighbor downscaling
        row_idx = (np.arange(new_h) / ratio).astype(int)
        col_idx = (np.arange(new_w) / ratio).astype(int)
        result = result[row_idx[:, None], col_idx[None, :]]

    return result


def _display_bar(current, total, start_time):
    """Print a progress bar to stdout (replicates MATLAB DisplayBar).

    Returns (percentage, bar_length).
    """
    pct = current / total * 100
    blen = int(current / total * 60)
    elapsed = time.time() - start_time

    if blen >= 60:
        bar = f"Finished!  [{''.join(['#' for _ in range(60)])}]{pct:6.1f}%"
        time_str = f"Time Used: {_format_seconds(elapsed)} s {'':10}{total} Rounds Processed"
    else:
        bar = f"Processing [{'#' * max(blen - 1, 0)}>{'-' * (60 - blen)}]{pct:6.1f}%"
        remaining = (elapsed / pct * 100) - elapsed if pct > 0 else 0
        cnt = f"{current}/{total} Processed"
        pad = 24 - len(cnt)
        if pad < 0:
            pad = 0
        time_str = (
            f"Time Used: {_format_seconds(elapsed)} s"
            f"{' ' * 10}"
            f"Time Remained: {_format_seconds(remaining)} s"
            f"{' ' * pad}{cnt}"
        )

    msg = f"\r{bar}\n{time_str}"
    sys.stdout.write("\033[1A\033[K" + msg + "\n")
    sys.stdout.flush()

    return pct, blen


def _format_seconds(s):
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = int(s % 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"
