"""Report failures that can be classified without logging source data."""


class DuplicateRecordError(RuntimeError):
    """The database query returned a file more than once."""


class IndexResponseError(RuntimeError):
    """The index response is incomplete or invalid."""


class InventoryError(RuntimeError):
    """The object listing is invalid or contains duplicate keys."""


class ObservationError(ValueError):
    """Source data cannot be safely classified."""
