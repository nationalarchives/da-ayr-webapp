import os
import warnings
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageEnhance
from skimage.metrics import structural_similarity as ssim


def _save_side_by_side_diff(
    baseline_image: Image.Image,
    actual_image: Image.Image,
    device: str,
    page_name: str,
) -> Path:
    diff_dir = Path(f"snapshot_diffs/{device}")
    diff_dir.mkdir(parents=True, exist_ok=True)

    exp_rgba = baseline_image.convert("RGBA")
    act_rgba = actual_image.convert("RGBA")

    width = max(exp_rgba.width, act_rgba.width)
    height = max(exp_rgba.height, act_rgba.height)

    exp_padded = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    act_padded = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    exp_padded.paste(exp_rgba, (0, 0))
    act_padded.paste(act_rgba, (0, 0))

    raw_diff = ImageChops.difference(exp_padded, act_padded).convert("L")
    mask = raw_diff.point(lambda p: 255 if p > 0 else 0)
    dimmed_actual = ImageEnhance.Brightness(act_padded).enhance(0.5)
    red_overlay = Image.new("RGBA", (width, height), (255, 0, 0, 255))
    diff_panel = Image.composite(red_overlay, dimmed_actual, mask)

    gap = 8
    combined = Image.new(
        "RGBA", (width * 3 + gap * 2, height), (200, 200, 200, 255)
    )
    combined.paste(exp_padded, (0, 0))
    combined.paste(diff_panel, (width + gap, 0))
    combined.paste(act_padded, ((width + gap) * 2, 0))

    diff_path = diff_dir / page_name
    combined.save(diff_path)
    return diff_path


def compare_snapshot(baseline_path, actual_image):
    baseline_image = Image.open(baseline_path).convert("L")
    actual_image = actual_image.convert("L")

    min_width = min(actual_image.width, baseline_image.width)
    min_height = min(actual_image.height, baseline_image.height)

    actual_cropped = actual_image.crop((0, 0, min_width, min_height))
    expected_cropped = baseline_image.crop((0, 0, min_width, min_height))

    actual_np = np.array(actual_cropped, dtype=np.uint8)
    expected_np = np.array(expected_cropped, dtype=np.uint8)

    if actual_np.shape != expected_np.shape:
        warnings.warn(f"Actual shape: {actual_np.shape}")
        warnings.warn(f"Expected shape: {expected_np.shape}")
        raise ValueError("Image sizes do not match")

    win_size = min(min(actual_np.shape[0:2]), 7)
    if win_size % 2 == 0:
        win_size -= 1

    score, _diff = ssim(actual_np, expected_np, full=True, win_size=win_size)
    return score >= 0.985, score


def assert_matches_snapshot(snapshot, device, page_name):
    baseline_path = f"snapshots/{device}/{page_name}"
    screenshot_image = Image.open(BytesIO(snapshot))

    if not os.path.exists(baseline_path):
        print(
            "Baseline snapshot not found — saving current screenshot as baseline."
        )
        os.makedirs(os.path.dirname(baseline_path), exist_ok=True)
        screenshot_image.save(baseline_path)
        return

    result, score = compare_snapshot(baseline_path, screenshot_image)

    if not result:
        with Image.open(baseline_path) as baseline_image:
            diff_path = _save_side_by_side_diff(
                baseline_image, screenshot_image, device, page_name
            )
        screenshot_image.save(baseline_path)
        raise AssertionError(
            f"{page_name} has changed. Similarity score: {score:.4f}. "
            f"Side-by-side diff saved to {diff_path}. Overwriting baseline snapshot."
        )
