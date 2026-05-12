"""TIFF export with montage, channel montage, compress, and resize support.

Mirrors MATLAB ND2TIF.m with simplified Pythonic API.
"""

import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from nd2reader_ywh._utils import _display_bar, compress_image


def export_tiff(
    file_or_path,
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
    """Export ND2 file to TIFF stack(s).

    Args:
        file_or_path: Path to .nd2 file or an open Nd2File instance.
        save_path: Directory to save TIFFs. Default: same as .nd2 file.
        layer0: Indices for innermost loop (e.g. time). Default: all.
        layer1: Indices for second loop (e.g. XY). For montage mode,
            a 2D array controls tile arrangement. Default: all.
        layer2: Indices for third+ loop. Default: all compressed.
        channel: Which channels to export. Default: all.
        montage: Tile Layer1 images into a single large frame.
        channel_montage: Tile different channels side-by-side.
            Implies montage=True and compress=True.
        channel_connect: Link all channels into one TIFF stack.
        compress: Convert 16-bit to 8-bit using min/max of first frame.
        resize: Resize image height (int) or True (defaults to 1080).
            Implies compress=True.

    Returns:
        list of output file paths.
    """
    from nd2reader_ywh._file import Nd2File

    if isinstance(file_or_path, Nd2File):
        f = file_or_path
        _close_after = False
    else:
        f = Nd2File(file_or_path)
        _close_after = True

    try:
        return _do_export(
            f, save_path, layer0, layer1, layer2, channel,
            montage, channel_montage, channel_connect, compress, resize,
        )
    finally:
        if _close_after:
            f.close()


def _do_export(
    f, save_path, layer0, layer1, layer2, channel,
    montage, channel_montage, channel_connect, compress, resize,
):
    if channel_montage:
        montage = True
    if channel_connect:
        montage = False
    if resize is True:
        resize = 1080
        compress = True
    elif isinstance(resize, (int, float)):
        compress = True

    nd2_path = Path(f._path)
    name = nd2_path.stem if hasattr(nd2_path, 'stem') else Path(str(f._path)).stem
    parent = nd2_path.parent if hasattr(nd2_path, 'parent') else Path(str(f._path)).parent
    if save_path is None:
        save_path = str(parent) + "/"
    tag = datetime.now().strftime("-%H-%M-%S")

    f.check_info()
    f.print_info()

    channel_count = f._uiComponents
    layer_count = f.coord_size
    exp = f.experiment or []

    # --- Resolve loop indices ---
    if channel is None:
        channel_idx = list(range(channel_count))
    else:
        channel_idx = np.atleast_1d(channel).flatten().tolist()

    if layer0 is None:
        l0_idx = list(range(exp[0]["count"] if exp else f.frame_count))
    else:
        l0_idx = np.atleast_1d(layer0).flatten().tolist()

    l1_idx = None
    l2_idx = None

    if layer1 is not None:
        l1_idx = np.atleast_2d(layer1)
    elif layer_count >= 2:
        l1_idx = np.arange(exp[1]["count"]).reshape(-1, 1)

    if layer2 is not None:
        l2_idx = np.atleast_1d(layer2).flatten()
    elif layer_count >= 3:
        prod_high = 1
        for loop in exp[2:]:
            prod_high *= loop["count"]
        l2_idx = np.arange(prod_high)

    output_files = []

    # --- Non-montage mode ---
    if not montage:
        output_files = _export_plain(
            f, name, save_path, tag, channel_idx, l0_idx, l1_idx, l2_idx,
            channel_connect, channel_count, compress, resize,
        )
    else:
        output_files = _export_montage(
            f, name, save_path, tag, channel_idx, l0_idx, l1_idx,
            channel_montage, channel_count, compress, resize,
        )
    return output_files


def _export_plain(
    f, name, save_path, tag, channel_idx, l0_idx, l1_idx, l2_idx,
    channel_connect, channel_count, compress, resize,
):
    output_files = []
    exp = f.experiment or []
    layer_count = len(exp)

    if layer_count == 1:
        if channel_connect:
            fname = f"{save_path}{name}{tag}_All.tif"
            output_files = [fname]
            imgs = _build_tif_stack(
                f, list(range(f.frame_count)), channel_idx, channel_count, compress, resize
            )
            _write_multipage_tif(fname, imgs)
        else:
            for ch in channel_idx:
                ch_name = f.metadata["channels"][ch]["channel"]["name"] if f.metadata else f"Ch{ch}"
                fname = f"{save_path}{name}{tag}_{ch_name}.tif"
                output_files.append(fname)
                imgs = _build_tif_stack(
                    f, [l0 - 1 for l0 in l0_idx], [ch], channel_count, compress, resize
                )
                _write_multipage_tif(fname, imgs)

    elif layer_count == 2:
        total = l0_idx[0] * l0_idx[-1] if l0_idx else f.frame_count
        # Build 2D index array: shape (L1, L0)
        n_l0 = exp[0]["count"]
        n_l1 = exp[1]["count"]
        seq_idx = np.arange(n_l0 * n_l1).reshape(n_l1, n_l0)

        filenames = {}
        for ch in channel_idx:
            ch_name = f.metadata["channels"][ch]["channel"]["name"] if f.metadata else f"Ch{ch}"
            for j_idx, j in enumerate(l1_idx.flatten()):
                l1_val = int(j)
                if channel_connect:
                    key = l1_val
                    filenames[key] = f"{save_path}{name}{tag}_All_{exp[1]['type']}_{l1_val + 1}.tif"
                else:
                    key = (ch, l1_val)
                    filenames[key] = f"{save_path}{name}{tag}_{ch_name}_{exp[1]['type']}_{l1_val + 1}.tif"

        output_files = list(set(filenames.values()))

        for i_idx, i in enumerate(l0_idx):
            l0_val = int(i) - 1
            frame_nums = [int(seq_idx[int(l1_val) - 1, l0_val]) for l1_val in l1_idx.flatten()]
            for fi, l1_val in zip(frame_nums, l1_idx.flatten()):
                l1_val = int(l1_val)
                data = f.read_frame(fi)
                for ch in channel_idx:
                    if channel_count > 1:
                        img = data[ch] if data.ndim == 3 else data
                    else:
                        img = data
                    if compress:
                        if l0_val == 0:
                            _min, _max = float(img.min()), float(img.max())
                        img = compress_image(img, _min, _max, resize)
                    img = Image.fromarray(img)

                    key = (ch, l1_val) if not channel_connect else l1_val
                    _append_to_tif(filenames[key], img)

            _display_bar(i_idx + 1, len(l0_idx), time.time())

    elif layer_count >= 3:
        n_l0 = exp[0]["count"]
        n_l1 = exp[1]["count"]
        prod_high = 1
        for loop in exp[2:]:
            prod_high *= loop["count"]
        seq_idx = np.arange(n_l0 * n_l1 * prod_high).reshape(prod_high, n_l1, n_l0)

        filenames = {}
        for ch in channel_idx:
            ch_name = f.metadata["channels"][ch]["channel"]["name"] if f.metadata else f"Ch{ch}"
            for j_idx, j in enumerate(l1_idx.flatten()):
                for k_idx, k in enumerate(l2_idx):
                    l1_val, l2_val = int(j), int(k)
                    key = (ch, l1_val, l2_val)
                    filenames[key] = (
                        f"{save_path}{name}{tag}_{ch_name}_"
                        f"{exp[1]['type']}_{l1_val + 1}_"
                        f"{exp[2]['type']}_{l2_val + 1}.tif"
                    )
        output_files = list(set(filenames.values()))

        for i_idx, i in enumerate(l0_idx):
            l0_val = int(i) - 1
            for l1_val in l1_idx.flatten():
                for l2_val in l2_idx:
                    l1_val, l2_val = int(l1_val), int(l2_val)
                    fi = int(seq_idx[l2_val, l1_val, l0_val])
                    data = f.read_frame(fi)
                    for ch in channel_idx:
                        img = data[ch] if data.ndim == 3 else data
                        if compress:
                            if i_idx == 0 and l1_val == l1_idx.flatten()[0] and l2_val == l2_idx[0]:
                                _min, _max = float(img.min()), float(img.max())
                            img = compress_image(img, _min, _max, resize)
                        img = Image.fromarray(img)
                        key = (ch, l1_val, l2_val)
                        _append_to_tif(filenames[key], img)
            _display_bar(i_idx + 1, len(l0_idx), time.time())

    return output_files


def _export_montage(
    f, name, save_path, tag, channel_idx, l0_idx, l1_idx,
    channel_montage, channel_count, compress, resize,
):
    output_files = []
    exp = f.experiment or []
    layer_count = len(exp)

    if l1_idx is None:
        l1_idx = np.arange(exp[1]["count"]).reshape(-1, 1) if layer_count >= 2 else np.array([[0]])

    l1_rows, l1_cols = l1_idx.shape
    ch_rows = len(channel_idx)
    ch_cols = 1

    if layer_count == 1:
        if not channel_montage:
            print("Only one loop, try ChannelMontage=on!")
            return []
        n_l0 = exp[0]["count"]
        seq_idx = np.arange(n_l0).reshape(1, n_l0)
        fname = f"{save_path}{name}{tag}_Montage.tif"
        output_files = [fname]

        for i_idx, i in enumerate(l0_idx):
            l0_val = int(i) - 1
            images = []
            for ch_idx, ch in enumerate(channel_idx):
                fi = int(seq_idx[0, l0_val])
                data = f.read_frame(fi)
                img = data[ch] if data.ndim == 3 else data
                if compress:
                    if i_idx == 0:
                        mins = {ch: float(img.min()) for ch in channel_idx}
                        maxs = {ch: float(img.max()) for ch in channel_idx}
                    img = compress_image(img, mins[ch], maxs[ch], resize)
                images.append(img)
            # Arrange channels in grid
            rows = [np.hstack(images[r * ch_cols:(r + 1) * ch_cols]) for r in range(ch_rows)]
            montage_img = np.vstack(rows)
            Image.fromarray(montage_img).save(fname, append=True)
            _display_bar(i_idx + 1, len(l0_idx), time.time())

    elif layer_count >= 2:
        n_l0 = exp[0]["count"]
        n_l1 = exp[1]["count"]
        seq_idx = np.arange(n_l0 * n_l1).reshape(n_l1, n_l0)

        if channel_montage:
            fname = f"{save_path}{name}{tag}_Montage.tif"
            output_files = [fname]
        else:
            for ch in channel_idx:
                ch_name = f.metadata["channels"][ch]["channel"]["name"] if f.metadata else f"Ch{ch}"
                fname = f"{save_path}{name}{tag}_Montage_{ch_name}.tif"
                output_files.append(fname)

        for i_idx, i in enumerate(l0_idx):
            l0_val = int(i) - 1
            channel_images = []
            for ch in channel_idx:
                tile_images = []
                for r in range(l1_rows):
                    row_tiles = []
                    for c in range(l1_cols):
                        l1_val = int(l1_idx[r, c]) - 1
                        fi = int(seq_idx[l1_val, l0_val])
                        data = f.read_frame(fi)
                        img = data[ch] if data.ndim == 3 else data
                        if compress:
                            if i_idx == 0 and r == 0 and c == 0:
                                mins = {}
                                maxs = {}
                            if i_idx == 0 and r == 0 and c == 0:
                                mins[ch] = float(img.min())
                                maxs[ch] = float(img.max())
                            img = compress_image(img, mins.get(ch), maxs.get(ch), resize)
                        row_tiles.append(img)
                    tile_images.append(np.hstack(row_tiles))
                montage_img = np.vstack(tile_images)
                channel_images.append(montage_img)

            if channel_montage:
                # Tile channels side by side
                rows = [np.hstack(channel_images[r * ch_cols:(r + 1) * ch_cols]) for r in range(ch_rows)]
                final = np.vstack(rows)
                Image.fromarray(final).save(fname, append=True)
            else:
                for ci, ch in enumerate(channel_idx):
                    fname = output_files[ci]
                    Image.fromarray(channel_images[ci]).save(fname, append=True)
            _display_bar(i_idx + 1, len(l0_idx), time.time())

    return output_files


def _build_tif_stack(f, seq_indices, channels, total_components, compress, resize):
    """Read frames and return list of PIL Images for a single TIFF."""
    imgs = []
    mins = {}
    maxs = {}
    for i, idx in enumerate(seq_indices):
        data = f.read_frame(idx)
        if total_components > 1:
            if len(channels) == 1:
                img = data[channels[0]]
            else:
                img = np.stack([data[ch] for ch in channels], axis=-1)
        else:
            img = data
        if compress:
            if i == 0:
                for ci, ch in enumerate(channels):
                    plane = data[ch] if total_components > 1 else data
                    mins[ch] = float(plane.min())
                    maxs[ch] = float(plane.max())
            if total_components > 1 and len(channels) > 1:
                # Multi-channel: compress each plane
                planes = []
                for ci, ch in enumerate(channels):
                    plane = data[ch]
                    planes.append(compress_image(plane, mins[ch], maxs[ch], resize))
                img = np.stack(planes, axis=-1)
            else:
                ch = channels[0]
                img = compress_image(img, mins[ch], maxs[ch], resize)
        imgs.append(Image.fromarray(img))
    return imgs


def _write_multipage_tif(fpath, imgs):
    """Write a list of PIL Images as a multi-page TIFF."""
    if not imgs:
        return
    imgs[0].save(fpath, append=False, compression="tiff_lzw")
    for img in imgs[1:]:
        img.save(fpath, append=True, compression="tiff_lzw")


def _append_to_tif(fpath, img):
    """Append one PIL Image to a multi-page TIFF, creating if needed."""
    fpath = str(fpath)
    if not Path(fpath).exists():
        img.save(fpath, compression="tiff_lzw")
    else:
        img.save(fpath, append=True, compression="tiff_lzw")
