class Nd2Error(Exception):
    """Base exception for all nd2reader errors."""


class Nd2LibraryLoadError(Nd2Error):
    """The ND2 SDK library could not be found or loaded."""


class Nd2FileOpenError(Nd2Error):
    """The ND2 file could not be opened (not found, corrupt, or wrong format)."""


class Nd2ReadError(Nd2Error):
    """Failed to read image data from the file."""


class Nd2CoordError(Nd2Error):
    """Invalid coordinate or coordinate conversion failed."""
