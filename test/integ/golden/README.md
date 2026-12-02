# Synthetic image golden

`mock_image.png` is the shared, checked-in expected output for the canonical
`DeadlineTestModelLoader → DeadlineTestSampler → SaveImage` workflow:
64×64 pixels, 8-bit RGB, every pixel `(17, 34, 51)` (`#112233`).

It was authored directly from that fixed pixel specification with Python's
standard-library PNG encoding below. It was not copied from ComfyUI, the
candidate custom nodes, or an OpenJD render. It contains no third-party assets,
model weights, inference output, or PNG metadata. This synthetic fixture is
intentionally committed; runtime local and worker images are not golden inputs.

SHA-256:
`ddf6c79fe47625d2fa3d7657f5237b7a8edf1d2e7e8b46bf21286b8693e23715`

The construction used was:

```python
import struct
import zlib
from pathlib import Path

def chunk(kind, data):
    return (
        struct.pack(">I", len(data)) + kind + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    )

pixels = (b"\0" + bytes((17, 34, 51)) * 64) * 64
png = b"\x89PNG\r\n\x1a\n"
png += chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
png += chunk(b"IDAT", zlib.compress(pixels))
png += chunk(b"IEND", b"")
Path("test/integ/golden/mock_image.png").write_bytes(png)
```

Tests compare both the local ComfyUI output and each submitted bundle's OpenJD
worker output directly with this committed golden. The shared Pillow helper requires
both images to be PNGs with matching dimensions, color modes and decoded pixel bytes.
PNG metadata and compression are ignored in pixel comparisons.
