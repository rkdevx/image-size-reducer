# Image Size Reducer

Author: Radhakrishan

Upload any photo, say the target size (KB or MB) and the output
format you want, get the image back at that size. The tool
binary-searches encoder quality to land at or just under your target
with the best quality that fits, and only resizes dimensions when
quality alone cannot get there.

## Formats

- **Input:** HEIC/HEIF (iPhone and Samsung high-quality photos),
  JPG, PNG, WebP, BMP, TIFF, GIF, AVIF
- **Output:** `jpg`, `png`, `webp`, `bmp`, `tiff`, `gif`, `avif`, `heic`

HEIC input defaults to JPG output, since most places that ask for a
size limit do not accept HEIC. Animated GIF/WebP uses the first frame.

## Install

```bash
pip install Pillow
pip install pillow-heif          # for HEIC/HEIF in and out
pip install pillow-avif-plugin   # for AVIF in and out
```

Everything else works with Pillow alone. If a plugin is missing, the
tool tells you exactly which one to install instead of crashing.

## Command line

```bash
# iPhone photo -> JPG at most 200 KB
python3 image_reducer.py IMG_1234.HEIC --target-kb 200 --format jpg

# target in MB, format of your choice
python3 image_reducer.py photo.png --target-mb 1.5 --format webp -o small.webp

# keep the input format, just shrink
python3 image_reducer.py photo.jpg --target-kb 100
```

## Library

```python
from image_reducer import reduce_image

result = reduce_image("IMG_1234.HEIC", target_kb=200, output_format="jpg")
result = reduce_image("photo.png", target_mb=1.5, output_format="webp")
print(result.output_path, result.final_kb, result.quality)
```

## How it works

- **Quality first.** Binary search over encoder quality 1–95 picks
  the highest quality whose output fits the target, so the result is
  as close to your size budget as the encoder allows.
- **Resize last.** Only if quality 1 still overflows does it scale
  dimensions down (15% steps) and search again. Formats without a
  quality knob (PNG, BMP, TIFF, GIF) meet the target by resizing —
  for small targets, `jpg`/`webp`/`avif` usually keep visibly
  better quality.
- **Already small?** If the input already fits and the format is
  unchanged, it is copied as-is — re-encoding would only lose quality.
- **Orientation** from EXIF is applied, so phone photos do not come
  out sideways.

"Exact size" means at or just under the target: encoders produce
discrete sizes, so the tool spends your whole size budget on quality
without crossing it.

## Tests

```bash
python3 -m unittest test_image_reducer -v
```
