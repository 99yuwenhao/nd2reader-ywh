"""nd2reader_ywh — Python SDK-based reader for Nikon ND2 microscopy files.

Usage:
    with Nd2File("image.nd2") as f:
        img = f.read_frame(0)
        f.print_info()

    # Export as TIFF
    export_tiff("image.nd2", compress=True, montage=True)
"""

from nd2reader_ywh._exceptions import (
    Nd2CoordError,
    Nd2Error,
    Nd2FileOpenError,
    Nd2LibraryLoadError,
    Nd2ReadError,
)
from nd2reader_ywh._export import export_tiff
from nd2reader_ywh._file import Nd2File

__version__ = "0.1.0"
__all__ = [
    "Nd2File",
    "Nd2Error",
    "Nd2LibraryLoadError",
    "Nd2FileOpenError",
    "Nd2ReadError",
    "Nd2CoordError",
    "read_single",
    "export_tiff",
    "__version__",
]


def read_single(filepath, seq_indices=None, component=None):
    """Convenience: open file, read frames, close.

    Args:
        filepath: Path to the .nd2 file.
        seq_indices: Sequence indices to read. Default: all frames.
        component: For multi-component images, return only this component.

    Returns:
        numpy array of shape (N, H, W) or (N, C, H, W).
    """
    with Nd2File(filepath) as f:
        if seq_indices is None:
            seq_indices = list(range(f.frame_count))
        return f.read_frames(seq_indices, component=component)
