# nd2reader-ywh

Python SDK-based reader for Nikon `.nd2` microscopy files. Wraps the official [Nd2ReadSdk](https://www.nd2sdk.com/) C library via `ctypes`, exposing full microscope metadata (channel names, stage positions, timestamps, objective settings, acquisition loops) as Python dicts and image data as numpy arrays.

## Installation

```bash
pip install -e /path/to/nd2reader_ywh
```

Requires Python >= 3.9, numpy and pillow.

## Quick start

```python
from nd2reader_ywh import Nd2File

with Nd2File("experiment.nd2") as f:
    print(f.channels)            # ['Phase Contrast 100ms', 'GFP 100ms']
    print(f.loops)               # [{'type': 'TimeLoop', 'count': 164}, {'type': 'XYPosLoop', 'count': 11}]
    print(f.shape)               # (2048, 2048)

    # Read a single frame
    img = f.read_frame(0)        # numpy array (H, W) or (C, H, W) for multi-channel

    # Read multiple frames as a stack
    stack = f.read_frames(range(10))  # (N, H, W) or (N, C, H, W)

    # Per-frame timestamps and stage positions
    timestamps = f.get_timestamps(range(100))   # (N,) array, ms
    positions = f.get_positions(range(100))     # (N, 3) array, um (X, Y, Z)
```

Or use the convenience function:

```python
from nd2reader_ywh import read_single

stack = read_single("experiment.nd2")                # read all frames
stack = read_single("experiment.nd2", range(10))     # read first 10 frames
```

## Nd2File API reference

### Metadata properties

| Property | Type | Description |
|---|---|---|
| `.attributes` | `dict` | Image attributes: width, height, bits per component, component count, pixel data type |
| `.metadata` | `dict` or `None` | Channels, microscope settings (objective, magnification, NA), volume calibration |
| `.experiment` | `list[dict]` or `None` | Acquisition loops: TimeLoop, XYPosLoop, ZStackLoop with counts and parameters |
| `.textinfo` | `dict` or `None` | Description, author, date, sample ID, etc. |
| `.channels` | `list[str]` | Channel names extracted from metadata |
| `.loops` | `list[dict]` | Loop types and counts extracted from experiment |
| `.frame_count` | `int` | Total number of frames (from `Lim_FileGetSeqCount`) |
| `.coord_size` | `int` | Number of coordinate dimensions (0 = single frame) |
| `.shape` | `(height, width)` | Image dimensions in pixels |
| `.component_count` | `int` | Number of color components per pixel |
| `.pixel_dtype` | `numpy.dtype` | Data type: `uint8`, `uint16`, or `float32` |

### Image reading

| Method | Returns | Description |
|---|---|---|
| `.read_frame(seq_idx)` | `ndarray (H,W)` or `(C,H,W)` | Single frame by 0-based sequence index |
| `.read_frames(seq_indices)` | `ndarray (N,H,W)` or `(N,C,H,W)` | Multi-frame stack |
| `.read_frame(seq_idx, component=c)` | `ndarray (H,W)` | Single component of a frame |

### Metadata validation & printing

| Method | Description |
|---|---|
| `.check_info()` | Validate and auto-fix metadata consistency between metadata/experiment/description |
| `.print_info()` | Print file summary (channels, loops, image count) to console |

### Per-frame metadata

| Method | Returns | Description |
|---|---|---|
| `.get_frame_metadata(seq_idx)` | `dict` | Full per-frame JSON metadata |
| `.get_timestamps(seq_indices)` | `ndarray (N,)` or `(N,C)` | Relative time in ms |
| `.get_positions(seq_indices)` | `ndarray (N,3)` or `(N,C,3)` | Stage position in um (X,Y,Z) |

### Coordinates

| Method | Description |
|---|---|
| `.coords_to_seq([t, z, ...])` | Convert logical loop indices → sequence index |
| `.seq_to_coords(idx)` | Convert sequence index → logical loop indices |

### TIFF export

| Method / Function | Description |
|---|---|
| `f.export_tiff(...)` or `export_tiff(path, ...)`  | Export ND2 to TIFF stack(s) |

Parameters (all optional):

```
export_tiff(
    file_or_path,         # .nd2 file path or Nd2File instance
    save_path=None,       # Output directory (default: same as .nd2)
    layer0=None,          # Indices for innermost loop (time). Default: all
    layer1=None,          # Indices for second loop (XY). 2D array controls montage layout
    layer2=None,          # Indices for third+ loop. Default: all compressed
    channel=None,         # Which channels to export. Default: all
    montage=False,        # Tile Layer1 images into one large frame
    channel_montage=False,# Tile channels side-by-side (implies montage=True)
    channel_connect=False,# Link all channels into one TIFF stack
    compress=False,       # 16-bit → 8-bit using min/max of first frame
    resize=None,          # Resize height (int) or True (defaults to 1080)
)
```

Example:
```python
from nd2reader_ywh import Nd2File, export_tiff

with Nd2File("timelapse.nd2") as f:
    # Export channels 0 and 2, time points 1-50, compress to 8-bit
    f.export_tiff(layer0=range(1, 51), channel=[0, 2], compress=True)

    # Montage: tile 4 XY positions in a 2x2 grid, combine channels side-by-side
    f.export_tiff(montage=True, channel_montage=True,
                  layer1=[[1, 2], [3, 4]], resize=1080)
```

### Image utilities

```python
from nd2reader_ywh._utils import compress_image

# 16-bit → 8-bit with optional resize
img8 = compress_image(img16, min_val=100, max_val=50000, target_height=1080)
```

## Supported platforms

| Platform | Architecture | SDK |
|---|---|---|
| macOS | arm64 (Apple Silicon) | Bundled (.dylib) |
| macOS | x86_64 (Intel) | Bundled (.dylib) |
| Windows | x64 | Bundled (.dll) |

## How it works

The package loads the Nd2ReadSdk shared library via Python's `ctypes`. The SDK provides 16 C functions that:

1. **Open/close** `.nd2` files (`Lim_FileOpenForReadUtf8`, `Lim_FileClose`)
2. **Return metadata as JSON strings** — attributes, metadata, experiment, textinfo, per-frame metadata
3. **Read image data** into a pre-allocated `LIMPICTURE` buffer
4. **Convert between sequence indices and logical coordinates** (loop indices)

Image data is returned as raw interleaved pixel buffers and deinterleaved into numpy arrays matching MATLAB's column-major reshape logic.

## Exceptions

| Exception | When |
|---|---|
| `Nd2Error` | Base for all errors |
| `Nd2LibraryLoadError` | SDK library cannot be found/loaded |
| `Nd2FileOpenError` | File does not exist, corrupt, or wrong format |
| `Nd2ReadError` | Image data read failed |
| `Nd2CoordError` | Invalid coordinate or conversion |

## License

MIT — based on the [MATLAB nd2reader](https://github.com/JacobZuo/nd2reader) by JacobZuo.

The bundled Nd2ReadSdk is provided by [Laboratory Imaging](https://www.laboratory-imaging.com/) under its own license.
