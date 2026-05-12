import ctypes

# --- LIMPICTURE struct ---

class LIMPICTURE(ctypes.Structure):
    """Mirrors the C _LIMPICTURE struct from Nd2ReadSdk.h."""

    _fields_ = [
        ("uiWidth", ctypes.c_uint),
        ("uiHeight", ctypes.c_uint),
        ("uiBitsPerComp", ctypes.c_uint),
        ("uiComponents", ctypes.c_uint),
        ("uiWidthBytes", ctypes.c_size_t),
        ("uiSize", ctypes.c_size_t),
        ("pImageData", ctypes.c_void_p),
    ]


def _bind_functions(lib):
    """Set argtypes and restype on all 16 SDK functions."""

    # File open/close
    lib.Lim_FileOpenForReadUtf8.argtypes = [ctypes.c_char_p]
    lib.Lim_FileOpenForReadUtf8.restype = ctypes.c_void_p

    lib.Lim_FileClose.argtypes = [ctypes.c_void_p]
    lib.Lim_FileClose.restype = None

    # Coordinate info
    lib.Lim_FileGetCoordSize.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetCoordSize.restype = ctypes.c_size_t

    lib.Lim_FileGetCoordInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    lib.Lim_FileGetCoordInfo.restype = ctypes.c_uint

    # Sequence count
    lib.Lim_FileGetSeqCount.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetSeqCount.restype = ctypes.c_uint

    # Coordinate conversion
    lib.Lim_FileGetSeqIndexFromCoords.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_uint),
    ]
    lib.Lim_FileGetSeqIndexFromCoords.restype = ctypes.c_int

    lib.Lim_FileGetCoordsFromSeqIndex.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_uint),
        ctypes.c_size_t,
    ]
    lib.Lim_FileGetCoordsFromSeqIndex.restype = ctypes.c_size_t

    # Metadata (all return char* — use c_void_p to avoid c_char_p auto-conversion
    # that would break the pointer for Lim_FileFreeString)
    lib.Lim_FileGetAttributes.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetAttributes.restype = ctypes.c_void_p

    lib.Lim_FileGetMetadata.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetMetadata.restype = ctypes.c_void_p

    lib.Lim_FileGetFrameMetadata.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    lib.Lim_FileGetFrameMetadata.restype = ctypes.c_void_p

    lib.Lim_FileGetTextinfo.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetTextinfo.restype = ctypes.c_void_p

    lib.Lim_FileGetExperiment.argtypes = [ctypes.c_void_p]
    lib.Lim_FileGetExperiment.restype = ctypes.c_void_p

    # Image data
    lib.Lim_InitPicture.argtypes = [
        ctypes.POINTER(LIMPICTURE),
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
    ]
    lib.Lim_InitPicture.restype = ctypes.c_size_t

    lib.Lim_FileGetImageData.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.POINTER(LIMPICTURE),
    ]
    lib.Lim_FileGetImageData.restype = ctypes.c_int

    lib.Lim_DestroyPicture.argtypes = [ctypes.POINTER(LIMPICTURE)]
    lib.Lim_DestroyPicture.restype = None

    lib.Lim_FileFreeString.argtypes = [ctypes.c_void_p]
    lib.Lim_FileFreeString.restype = None
