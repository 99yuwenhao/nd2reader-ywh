import ctypes
import os
import platform
import sys
from pathlib import Path

from nd2reader_ywh._exceptions import Nd2LibraryLoadError
from nd2reader_ywh._sdk_bindings import _bind_functions

_sdk_lib = None


def _detect_platform():
    """Return (sdk_subdir, lib_name) for the current platform."""
    if sys.platform == "darwin":
        arch = platform.machine()
        if arch == "arm64":
            return "macos_arm64", "libnd2readsdk-shared.dylib"
        elif arch == "x86_64":
            return "macos_x86_64", "libnd2readsdk-shared.dylib"
        else:
            raise Nd2LibraryLoadError(f"Unsupported macOS architecture: {arch}")
    elif sys.platform == "win32":
        if sys.maxsize > 2**32:
            return "windows_x64", "Nd2ReadSdk.dll"
        else:
            raise Nd2LibraryLoadError("32-bit Windows is not supported")
    else:
        raise Nd2LibraryLoadError(f"Unsupported platform: {sys.platform}")


def get_sdk():
    """Load and return the ND2 Read SDK shared library (lazy singleton)."""
    global _sdk_lib
    if _sdk_lib is not None:
        return _sdk_lib

    sdk_subdir, lib_name = _detect_platform()
    bin_dir = Path(__file__).parent / "sdk" / sdk_subdir / "bin"

    if not bin_dir.exists():
        raise Nd2LibraryLoadError(
            f"SDK binary directory not found: {bin_dir}. "
            f"Ensure the package was installed with SDK binaries included."
        )

    lib_path = bin_dir / lib_name
    if not lib_path.exists():
        raise Nd2LibraryLoadError(f"SDK library not found: {lib_path}")

    if sys.platform == "darwin":
        dyld_path = str(bin_dir.resolve())
        current = os.environ.get("DYLD_LIBRARY_PATH", "")
        if current:
            os.environ["DYLD_LIBRARY_PATH"] = f"{dyld_path}:{current}"
        else:
            os.environ["DYLD_LIBRARY_PATH"] = dyld_path

        try:
            _sdk_lib = ctypes.CDLL(str(lib_path.resolve()))
        except OSError as exc:
            raise Nd2LibraryLoadError(
                f"Failed to load SDK library from {lib_path}: {exc}"
            ) from exc

    elif sys.platform == "win32":
        try:
            os.add_dll_directory(str(bin_dir.resolve()))
        except AttributeError:
            pass
        try:
            _sdk_lib = ctypes.CDLL(str(lib_path.resolve()))
        except OSError as exc:
            raise Nd2LibraryLoadError(
                f"Failed to load SDK library from {lib_path}: {exc}"
            ) from exc

    _bind_functions(_sdk_lib)
    return _sdk_lib
