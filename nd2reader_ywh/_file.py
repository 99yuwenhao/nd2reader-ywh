import ctypes
import json
import re
import warnings
from pathlib import Path
from typing import Optional, Sequence, Union

import numpy as np

from nd2reader_ywh._exceptions import Nd2CoordError, Nd2FileOpenError, Nd2ReadError
from nd2reader_ywh._sdk_bindings import LIMPICTURE
from nd2reader_ywh._sdk_loader import get_sdk

_CTYPE_MAP = {
    np.dtype("uint8"): ctypes.c_uint8,
    np.dtype("uint16"): ctypes.c_uint16,
    np.dtype("float32"): ctypes.c_float,
}


def _get_string(hfile, getter, *args):
    """Call a metadata SDK function, extract null-terminated JSON, and free."""
    lib = get_sdk()
    ptr = getter(hfile, *args)
    if not ptr:
        return None
    try:
        raw = ctypes.string_at(ptr)
        if not raw:
            return None
        return json.loads(raw.decode("utf-8"))
    finally:
        lib.Lim_FileFreeString(ptr)


def _validate_width(attributes):
    """Check and fix image width vs widthBytes. Mirrors ND2Open.m."""
    expected = (attributes["widthBytes"] * 8) / (
        attributes["componentCount"] * attributes["bitsPerComponentInMemory"]
    )
    actual = attributes["widthPx"]
    if attributes["widthBytes"] != (
        actual * attributes["componentCount"] * attributes["bitsPerComponentInMemory"] // 8
    ):
        warnings.warn("Image width does not fit width bytes. Resetting image width.")
        attributes["originalWidthPx"] = actual
        attributes["widthPx"] = int(expected)
    return attributes


class Nd2File:
    """Read Nikon ND2 files via the official ND2 Read SDK.

    Supports context manager protocol:

        with Nd2File("image.nd2") as f:
            print(f.attributes)
            img = f.read_frame(0)

    Image data is returned as numpy arrays. Multi-component images
    are deinterleaved and returned as (C, H, W) or (N, C, H, W).
    """

    def __init__(self, filepath: Union[str, Path]):
        self._lib = get_sdk()
        self._path = Path(filepath)
        self._handle = None
        self._picture = None
        self._closed = False

        # Lazy metadata caches
        self._cached_attributes = None
        self._cached_metadata = None
        self._cached_experiment = None
        self._cached_textinfo = None

        # Derived image properties
        self._uiWidth = 0
        self._uiHeight = 0
        self._uiComponents = 0
        self._uiBitsPerComp = 0
        self._dtype = None
        self._npy_ctype = None

        self._open()

    def _open(self):
        path_bytes = str(self._path).encode("utf-8")
        self._handle = self._lib.Lim_FileOpenForReadUtf8(path_bytes)
        if not self._handle:
            raise Nd2FileOpenError(f"Cannot open file: {self._path}")

        attrs = _get_string(self._handle, self._lib.Lim_FileGetAttributes)
        if attrs is None:
            raise Nd2FileOpenError(f"Cannot read attributes from: {self._path}")
        attrs = _validate_width(attrs)
        self._cached_attributes = attrs

        self._uiWidth = attrs["widthPx"]
        self._uiHeight = attrs["heightPx"]
        self._uiComponents = attrs["componentCount"]
        self._uiBitsPerComp = attrs["bitsPerComponentInMemory"]

        pixel_type = attrs.get("pixelDataType", "unsigned")
        if pixel_type == "float":
            self._dtype = np.dtype("float32")
        elif self._uiBitsPerComp == 8:
            self._dtype = np.dtype("uint8")
        else:
            self._dtype = np.dtype("uint16")
        self._npy_ctype = _CTYPE_MAP[self._dtype]

        self._picture = LIMPICTURE()
        self._lib.Lim_InitPicture(
            ctypes.byref(self._picture),
            self._uiWidth,
            self._uiHeight,
            self._uiBitsPerComp,
            self._uiComponents,
        )

        # Read frame 0 to validate
        result = self._lib.Lim_FileGetImageData(
            self._handle, ctypes.c_uint(0), ctypes.byref(self._picture)
        )
        if result < 0:
            raise Nd2ReadError(f"Failed to read initial frame, error code {result}")

    # --- Metadata properties (lazy-loaded) ---

    @property
    def attributes(self):
        return self._cached_attributes

    @property
    def metadata(self):
        if self._cached_metadata is None:
            self._cached_metadata = _get_string(
                self._handle, self._lib.Lim_FileGetMetadata
            )
        return self._cached_metadata

    @property
    def experiment(self):
        if self._cached_experiment is None:
            self._cached_experiment = _get_string(
                self._handle, self._lib.Lim_FileGetExperiment
            )
        return self._cached_experiment

    @property
    def textinfo(self):
        if self._cached_textinfo is None:
            self._cached_textinfo = _get_string(
                self._handle, self._lib.Lim_FileGetTextinfo
            )
        return self._cached_textinfo

    @property
    def frame_count(self):
        return self._lib.Lim_FileGetSeqCount(self._handle)

    @property
    def coord_size(self):
        return self._lib.Lim_FileGetCoordSize(self._handle)

    @property
    def shape(self):
        return (self._uiHeight, self._uiWidth)

    @property
    def component_count(self):
        return self._uiComponents

    @property
    def bits_per_component(self):
        return self._uiBitsPerComp

    @property
    def pixel_dtype(self):
        return self._dtype

    @property
    def channels(self):
        md = self.metadata
        if md and "channels" in md:
            return [ch.get("channel", {}).get("name", f"Ch{i}")
                    for i, ch in enumerate(md["channels"])]
        return [f"Ch{i}" for i in range(self._uiComponents)]

    @property
    def loops(self):
        exp = self.experiment
        if exp and isinstance(exp, list):
            return [{"type": e.get("type", "Unknown"),
                     "count": e.get("count", 1),
                     "nestingLevel": e.get("nestingLevel", i)}
                    for i, e in enumerate(exp)]
        return []

    # --- Info validation & printing (mirrors CheckInfo.m / PrintInfo.m) ---

    def _parse_description(self):
        """Parse description text for Dimensions and Channel/Plane info."""
        ti = self.textinfo
        desc = ""
        if ti and "description" in ti:
            desc = ti["description"]
        elif ti and "capturing" in ti:
            pass

        desc = desc.replace("'", "")
        desc = desc.replace("\x00", " ")

        lines = desc.split("\r")
        dimensions = []
        channels_info = []

        # Parse Dimensions
        dim_match = re.search(r'Dimensions:\s*(.+?)(?:\r|$)', desc)
        if dim_match:
            dim_str = dim_match.group(1).replace("x", "")
            parts = dim_str.split()
            for part in parts:
                m = re.match(r'(\w+)\((\d+)\)', part)
                if m:
                    name = m.group(1)
                    size = int(m.group(2))
                    if name:
                        dimensions.append({"name": name, "size": size})

        # Parse Planes (channel info)
        plane_count_match = re.search(r'Planes:\s*(\d+)', desc)
        if plane_count_match:
            channel_count = int(plane_count_match.group(1))
            plane_matches = list(re.finditer(r'Plane #\d+\s+(.+?)(?:\r|$)', desc))
            for m in plane_matches:
                channels_info.append({"name": m.group(1).strip()})
        else:
            channel_count = 1
            name_match = re.search(r'Name:\s*(.+?)(?:\r|$)', desc)
            if name_match:
                channels_info.append({"name": name_match.group(1).strip()})

        return dimensions, channel_count, channels_info

    def check_info(self):
        """Validate and fix metadata consistency between metadata/experiment/description.

        Mirrors MATLAB CheckInfo.m: compares channel info from metadata vs
        description, loop info from experiment vs description, validates
        CoordSize and total image count. Warnings are emitted for mismatches;
        if metadata or experiment is missing, they are reconstructed from the
        description text.
        """
        dimensions, desc_ch_count, desc_channels = self._parse_description()
        md = self.metadata
        exp = self.experiment
        issues = []

        # --- Validate channels ---
        if md is None or "channels" not in md:
            warnings.warn(
                "Cannot get Metadata. Setting channel information "
                "from ImageInfo.description."
            )
            if md is None:
                self._cached_metadata = {}
            self._cached_metadata["contents"] = {"channelCount": desc_ch_count}
            self._cached_metadata["channels"] = [
                {"channel": {"name": ch["name"]}} for ch in desc_channels
            ]
        else:
            md_ch_count = md.get("contents", {}).get("channelCount", 0)
            if md_ch_count != desc_ch_count:
                warnings.warn("Channel number mismatch between metadata and description.")
            for i in range(min(len(desc_channels), len(md.get("channels", [])))):
                md_name = md["channels"][i].get("channel", {}).get("name", "")
                desc_name = desc_channels[i]["name"]
                if md_name != desc_name:
                    warnings.warn(
                        f"Channel {i + 1} name mismatch: '{md_name}' vs '{desc_name}'."
                    )

        # --- Validate experiment / loops ---
        if (exp is None or len(exp) == 0) and len(dimensions) == 0:
            warnings.warn(
                "Cannot get Experiment Info. No loops found in description either."
            )
            self._cached_experiment = [
                {"count": d["size"], "type": d["name"] + "loop", "nestingLevel": i}
                for i, d in enumerate(dimensions)
            ]
        elif exp is None or len(exp) == 0:
            warnings.warn(
                "Cannot get Experiment Info. Setting loops from description."
            )
            self._cached_experiment = [
                {"count": d["size"], "type": d["name"] + "loop", "nestingLevel": i}
                for i, d in enumerate(dimensions)
            ]
        else:
            for i in range(min(len(dimensions), len(exp))):
                d_name = dimensions[i]["name"]
                e_type = exp[i].get("type", "")
                if d_name.lower() not in e_type.lower():
                    warnings.warn(
                        f"Loop {i + 1} name mismatch: '{e_type}' vs '{d_name}loop'. "
                        "Using description."
                    )
                    exp[i]["type"] = d_name + "loop"
                if exp[i].get("count") != dimensions[i]["size"]:
                    warnings.warn(
                        f"Loop {i + 1} size mismatch in {exp[i].get('type')}. "
                        "Using description."
                    )
                    exp[i]["count"] = dimensions[i]["size"]

        # --- Validate CoordSize ---
        exp = self.experiment
        if exp and self.coord_size != len(exp):
            warnings.warn(
                f"CoordSize mismatch: SDK reports {self.coord_size}, "
                f"experiment has {len(exp)} loops."
            )
        # --- Validate image count ---
        if exp:
            expected = 1
            for e in exp:
                expected *= e.get("count", 1)
            if expected != self.frame_count:
                if expected == self._cached_attributes.get("sequenceCount"):
                    warnings.warn("Image count mismatch. Using calculated count.")
                else:
                    warnings.warn(
                        f"Image count mismatch: expected {expected}, "
                        f"got {self.frame_count}. Using SDK value."
                    )

        return issues

    def print_info(self):
        """Print file summary to stdout. Mirrors MATLAB PrintInfo.m."""
        md = self.metadata
        exp = self.experiment

        ch_count = md.get("contents", {}).get("channelCount", self._uiComponents) if md else self._uiComponents
        total_images = self.frame_count * self._uiComponents

        print(f"There are {total_images} images in {ch_count} channel(s).")

        if md and "channels" in md:
            for i, ch in enumerate(md["channels"]):
                name = ch.get("channel", {}).get("name", f"Ch{i + 1}")
                print(f"The No. {i + 1} channel is: {name}")
        else:
            print("Channel info is in ImageInfo.description -> Plane Name")

        if exp is None or len(exp) == 0:
            print("Loop info is in ImageInfo.description -> Dimensions")
        else:
            print(f"Images are captured in {len(exp)} layer(s) of loops")
            for i, loop in enumerate(exp):
                print(
                    f"The No. {i} layer is: {loop.get('count')} "
                    f"{loop.get('type', 'Unknown')}"
                )

    # --- Image reading ---

    def read_frame(self, seq_idx: int, component: Optional[int] = None) -> np.ndarray:
        """Read a single frame by sequence index.

        Returns (H, W) for single component or (C, H, W) for multi-component.
        If `component` is specified, returns only that component as (H, W).
        """
        result = self._lib.Lim_FileGetImageData(
            self._handle, ctypes.c_uint(seq_idx), ctypes.byref(self._picture)
        )
        if result < 0:
            raise Nd2ReadError(
                f"Failed to read frame {seq_idx}, error code {result}"
            )

        total = self._picture.uiWidth * self._picture.uiHeight * self._picture.uiComponents
        c_buf = (self._npy_ctype * total).from_address(self._picture.pImageData)
        data = np.copy(np.ctypeslib.as_array(c_buf))
        return self._reshape_frame(data, component)

    def read_frames(
        self,
        seq_indices: Sequence[int],
        component: Optional[int] = None,
    ) -> np.ndarray:
        """Read multiple frames into a 3D or 4D stack.

        Returns (N, H, W) for single component, (N, C, H, W) for multi-component,
        or (N, H, W) if `component` is specified.
        """
        n_frames = len(seq_indices)
        if self._uiComponents == 1 or component is not None:
            stack = np.empty((n_frames, self._uiHeight, self._uiWidth), dtype=self._dtype)
            for i, idx in enumerate(seq_indices):
                stack[i] = self.read_frame(idx, component=component)
        else:
            stack = np.empty(
                (n_frames, self._uiComponents, self._uiHeight, self._uiWidth),
                dtype=self._dtype,
            )
            for i, idx in enumerate(seq_indices):
                stack[i] = self.read_frame(idx, component=None)
        return stack

    def _reshape_frame(
        self, data: np.ndarray, component: Optional[int] = None
    ) -> np.ndarray:
        """Deinterleave flat data into (H, W) or (C, H, W)."""
        if self._uiComponents == 1:
            return data.reshape(self._uiHeight, self._uiWidth)

        sep = data.reshape(self._uiWidth * self._uiHeight, self._uiComponents)
        if component is not None:
            return sep[:, component].reshape(self._uiHeight, self._uiWidth)
        # Return all components: (C, H, W)
        return sep.T.reshape(self._uiComponents, self._uiHeight, self._uiWidth)

    # --- Per-frame metadata ---

    def get_frame_metadata(self, seq_idx: int):
        """Get per-frame metadata JSON as a dict."""
        return _get_string(
            self._handle, self._lib.Lim_FileGetFrameMetadata, ctypes.c_uint(seq_idx)
        )

    def get_timestamps(self, seq_indices: Sequence[int]) -> np.ndarray:
        """Get relative timestamps (ms) for each sequence index.

        Returns (N,) for single channel, (N, C) for multi-channel.
        """
        md0 = self.get_frame_metadata(0)
        if md0 is None or "channels" not in md0:
            return np.full(len(seq_indices), np.nan)

        n_chan = len(md0["channels"])
        timestamps = np.zeros((len(seq_indices), n_chan), dtype=np.float64)

        for i, idx in enumerate(seq_indices):
            fm = self.get_frame_metadata(idx)
            if fm and "channels" in fm:
                for ch in range(n_chan):
                    timestamps[i, ch] = fm["channels"][ch].get("time", {}).get(
                        "relativeTimeMs", np.nan
                    )

        if n_chan == 1:
            return timestamps[:, 0]
        return timestamps

    def get_positions(self, seq_indices: Sequence[int]) -> np.ndarray:
        """Get stage positions (um) for each sequence index.

        Returns (N, 3) for single channel, (N, C, 3) for multi-channel.
        """
        md0 = self.get_frame_metadata(0)
        if md0 is None or "channels" not in md0:
            return np.full((len(seq_indices), 3), np.nan)

        n_chan = len(md0["channels"])
        positions = np.zeros((len(seq_indices), n_chan, 3), dtype=np.float64)

        for i, idx in enumerate(seq_indices):
            fm = self.get_frame_metadata(idx)
            if fm and "channels" in fm:
                for ch in range(n_chan):
                    pos = fm["channels"][ch].get("position", {}).get(
                        "stagePositionUm", [np.nan] * 3
                    )
                    positions[i, ch, :] = pos[:3]

        if n_chan == 1:
            return positions[:, 0, :]
        return positions

    # --- Coordinate conversion ---

    def coords_to_seq(self, coords: Sequence[int]) -> int:
        """Convert logical coordinates to sequence index."""
        c_arr = (ctypes.c_uint * len(coords))(*coords)
        out = ctypes.c_uint(0)
        ok = self._lib.Lim_FileGetSeqIndexFromCoords(
            self._handle, c_arr, len(coords), ctypes.byref(out)
        )
        if not ok:
            raise Nd2CoordError(f"Invalid coordinates: {list(coords)}")
        return out.value

    def seq_to_coords(self, seq_idx: int) -> tuple:
        """Convert sequence index to logical coordinates."""
        ndim = self.coord_size
        if ndim == 0:
            return ()
        c_arr = (ctypes.c_uint * ndim)()
        self._lib.Lim_FileGetCoordsFromSeqIndex(
            self._handle, ctypes.c_uint(seq_idx), c_arr, ndim
        )
        return tuple(c_arr)

    # --- TIFF export ---

    def export_tiff(
        self,
        save_path=None,
        layer0=None,
        layer1=None,
        layer2=None,
        channel=None,
        montage=False,
        channel_montage=False,
        channel_connect=False,
        compress=False,
        resize=None,
    ):
        """Export to TIFF stack(s). See nd2reader_ywh._export.export_tiff for docs."""
        from nd2reader_ywh._export import export_tiff as _export_tiff

        return _export_tiff(
            self, save_path=save_path, layer0=layer0, layer1=layer1, layer2=layer2,
            channel=channel, montage=montage, channel_montage=channel_montage,
            channel_connect=channel_connect, compress=compress, resize=resize,
        )

    # --- Cleanup ---

    def close(self):
        """Close the file and free all SDK resources."""
        if self._closed:
            return
        if self._picture is not None:
            self._lib.Lim_DestroyPicture(ctypes.byref(self._picture))
            self._picture = None
        if self._handle is not None:
            self._lib.Lim_FileClose(self._handle)
            self._handle = None
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def __del__(self):
        if not self._closed:
            try:
                self.close()
            except Exception:
                pass

    def __repr__(self):
        state = "closed" if self._closed else "open"
        return (
            f"Nd2File('{self._path}', {state}, "
            f"{self._uiWidth}x{self._uiHeight}, "
            f"components={self._uiComponents})"
        )
