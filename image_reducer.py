"""Image size reducer: shrink any image to a target size.

Author: Radhakrishan

Input:  HEIC/HEIF (iPhone and Samsung high-quality photos), JPG, PNG,
        WebP, BMP, TIFF, GIF, AVIF — anything Pillow can open, plus
        HEIC/AVIF through optional plugins (see README).
Output: your choice of format — jpg, png, webp, bmp, tiff, gif,
        avif or heic — at a target size in KB or MB.

Give it a photo and a target size; it adjusts encoder quality (and,
only if quality alone is not enough, dimensions) to land at or just
under the target while keeping the best quality it can.

Library use:
    from image_reducer import reduce_image
    result = reduce_image("IMG_1234.HEIC", target_kb=200, output_format="jpg")
    result = reduce_image("photo.png", target_mb=1.5, output_format="webp")

Command line:
    python3 image_reducer.py IMG_1234.HEIC --target-kb 200 --format jpg
    python3 image_reducer.py photo.png --target-mb 1.5 --format webp -o small.webp

Notes:
- "Exact size" means at or just under the target: encoders produce
  discrete sizes, so the tool picks the highest quality whose output
  fits, searching quality by binary search.
- Formats without a quality knob (PNG, BMP, TIFF, GIF) meet the
  target by resizing; converting to JPG/WebP/AVIF usually reaches
  small targets with better quality.
- Animated GIF/WebP input uses the first frame.
- If the input already fits and the format is unchanged, it is
  copied as-is (re-encoding would only lose quality).
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
from dataclasses import dataclass
from typing import Optional, Tuple

from PIL import Image

# Optional format plugins. HEIC/HEIF (iPhone, Samsung) needs
# pillow-heif; AVIF needs pillow-avif-plugin. Everything else works
# with Pillow alone, and missing plugins produce a clear error
# instead of a crash.
try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    _HEIF_OK = True
except ImportError:  # pragma: no cover - depends on environment
    _HEIF_OK = False

try:
    import pillow_avif  # noqa: F401  (registers AVIF with Pillow)

    _AVIF_OK = True
except ImportError:  # pragma: no cover - depends on environment
    _AVIF_OK = False

__all__ = ["reduce_image", "ReduceResult", "INPUT_FORMATS", "OUTPUT_FORMATS"]

INPUT_FORMATS = ("heic", "heif", "jpg", "jpeg", "png", "webp", "bmp",
                 "tiff", "tif", "gif", "avif")
OUTPUT_FORMATS = ("jpg", "png", "webp", "bmp", "tiff", "gif", "avif", "heic")

_EXT_TO_FORMAT = {
    "jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP",
    "bmp": "BMP", "tiff": "TIFF", "tif": "TIFF", "gif": "GIF",
    "avif": "AVIF", "heic": "HEIF", "heif": "HEIF",
}
_QUALITY_FORMATS = {"JPEG", "WEBP", "AVIF", "HEIF"}


@dataclass(frozen=True)
class ReduceResult:
    output_path: str
    original_kb: float
    final_kb: float
    quality: Optional[int]  # None when copied unchanged or no quality knob
    resized: bool
    width: int
    height: int
    output_format: str


def _check_plugin(fmt: str) -> None:
    if fmt == "HEIF" and not _HEIF_OK:
        raise RuntimeError(
            "HEIC/HEIF support needs the pillow-heif plugin: "
            "pip install pillow-heif")
    if fmt == "AVIF" and not _AVIF_OK:
        raise RuntimeError(
            "AVIF support needs the pillow-avif-plugin plugin: "
            "pip install pillow-avif-plugin")


def _prepare(img: Image.Image, fmt: str) -> Image.Image:
    """First frame, orientation applied, mode suited to the output."""
    if getattr(img, "is_animated", False):
        img.seek(0)
    try:
        from PIL import ImageOps

        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    if fmt in ("JPEG", "BMP"):
        return img.convert("RGB")
    if fmt == "GIF":
        return img.convert("P", palette=Image.ADAPTIVE)
    if img.mode in ("RGBA", "LA", "P") and fmt in ("WEBP", "PNG", "TIFF", "AVIF", "HEIF"):
        return img.convert("RGBA")
    return img.convert("RGB")


def _encode(img: Image.Image, fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    prepared = _prepare(img, fmt)
    if fmt == "JPEG":
        prepared.save(buf, "JPEG", quality=quality, optimize=True)
    elif fmt == "WEBP":
        prepared.save(buf, "WEBP", quality=quality, method=6)
    elif fmt == "AVIF":
        prepared.save(buf, "AVIF", quality=quality)
    elif fmt == "HEIF":
        prepared.save(buf, "HEIF", quality=quality)
    elif fmt == "PNG":
        prepared.save(buf, "PNG", optimize=True)
    elif fmt == "TIFF":
        prepared.save(buf, "TIFF", compression="tiff_lzw")
    elif fmt == "GIF":
        prepared.save(buf, "GIF", optimize=True)
    elif fmt == "BMP":
        prepared.save(buf, "BMP")
    else:  # pragma: no cover - guarded by caller
        raise ValueError(f"unsupported format: {fmt}")
    return buf.getvalue()


def _best_quality(img: Image.Image, fmt: str, target_bytes: int) -> Optional[Tuple[bytes, int]]:
    """Highest quality (1-95) whose encoding fits, via binary search."""
    lo, hi, best = 1, 95, None
    while lo <= hi:
        mid = (lo + hi) // 2
        data = _encode(img, fmt, mid)
        if len(data) <= target_bytes:
            best = (data, mid)
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _shrink_to_fit(img: Image.Image, fmt: str, target_bytes: int) -> Tuple[bytes, Optional[int], bool]:
    """Quality search first; resize only when quality alone overflows."""
    current, resized = img, False
    while True:
        if fmt in _QUALITY_FORMATS:
            found = _best_quality(current, fmt, target_bytes)
            if found is not None:
                return found[0], found[1], resized
        else:
            data = _encode(current, fmt, 0)
            if len(data) <= target_bytes:
                return data, None, resized
        if min(current.size) <= 16:
            data = _encode(current, fmt, 1)
            return data, (1 if fmt in _QUALITY_FORMATS else None), resized
        new_size = (max(16, int(current.width * 0.85)),
                    max(16, int(current.height * 0.85)))
        current = current.resize(new_size, Image.LANCZOS)
        resized = True


def reduce_image(
    input_path: str,
    target_kb: Optional[float] = None,
    output_path: Optional[str] = None,
    output_format: Optional[str] = None,
    target_mb: Optional[float] = None,
) -> ReduceResult:
    """Reduce *input_path* to at most the target size. Returns a summary.

    Give exactly one of *target_kb* / *target_mb*. *output_format* is
    one of OUTPUT_FORMATS; default keeps the input format (HEIC input
    defaults to JPG output, since most places that ask for a size
    limit do not accept HEIC).
    """
    if (target_kb is None) == (target_mb is None):
        raise ValueError("give exactly one of target_kb / target_mb")
    if target_mb is not None:
        target_kb = target_mb * 1024
    if target_kb <= 0:
        raise ValueError("target size must be positive")
    target_bytes = int(target_kb * 1024)
    original_bytes = os.path.getsize(input_path)

    in_ext = os.path.splitext(input_path)[1].lstrip(".").lower()
    if in_ext in ("heic", "heif"):
        _check_plugin("HEIF")
    if in_ext == "avif":
        _check_plugin("AVIF")

    ext = (output_format or ("jpg" if in_ext in ("heic", "heif") else in_ext)).lower()
    if ext not in OUTPUT_FORMATS:
        raise ValueError(
            f"unsupported output format: {ext!r} (use {', '.join(OUTPUT_FORMATS)})")
    fmt = _EXT_TO_FORMAT[ext]
    _check_plugin(fmt)

    if output_path is None:
        stem = os.path.splitext(input_path)[0]
        output_path = f"{stem}_reduced.{ext}"

    with Image.open(input_path) as img:
        img.load()
        width, height = img.size
        same_format = _EXT_TO_FORMAT.get(in_ext) == fmt
        if original_bytes <= target_bytes and same_format:
            shutil.copyfile(input_path, output_path)
            return ReduceResult(output_path, original_bytes / 1024,
                                original_bytes / 1024, None, False,
                                width, height, ext)
        data, quality, resized = _shrink_to_fit(img, fmt, target_bytes)
        if resized:
            with Image.open(io.BytesIO(data)) as out:
                width, height = out.size

    with open(output_path, "wb") as fh:
        fh.write(data)
    return ReduceResult(output_path, original_bytes / 1024, len(data) / 1024,
                        quality, resized, width, height, ext)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reduce any image to a target size (KB or MB) and format.")
    parser.add_argument("input",
                        help="input image (HEIC/HEIF, JPG, PNG, WebP, BMP, TIFF, GIF, AVIF)")
    size = parser.add_mutually_exclusive_group(required=True)
    size.add_argument("--target-kb", type=float, help="target size in KB")
    size.add_argument("--target-mb", type=float, help="target size in MB")
    parser.add_argument("--format", choices=OUTPUT_FORMATS,
                        help="output format (default: keep input format, HEIC -> jpg)")
    parser.add_argument("-o", "--output", help="output path")
    args = parser.parse_args()

    result = reduce_image(args.input, target_kb=args.target_kb,
                          target_mb=args.target_mb,
                          output_path=args.output, output_format=args.format)
    print(f"{result.output_path}: {result.original_kb:.1f} KB -> {result.final_kb:.1f} KB"
          f" (format={result.output_format}, quality={result.quality},"
          f" resized={result.resized}, {result.width}x{result.height})")


if __name__ == "__main__":
    main()
