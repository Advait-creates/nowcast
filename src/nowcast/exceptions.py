"""Domain-specific errors for configuration, downloads, and parsing."""


class NowcastError(Exception):
    """Base error for the nowcast package."""


class CatalogError(NowcastError):
    """Raised when the series catalog is missing or invalid."""


class FredError(NowcastError):
    """Raised when a FRED or ALFRED request fails."""


class FredParseError(FredError):
    """Raised when a FRED/ALFRED payload cannot be parsed."""


class CacheError(NowcastError):
    """Raised when the local cache cannot be read or written."""


class PipelineError(NowcastError):
    """Raised when a transformation, alignment, or vintage panel is invalid."""
