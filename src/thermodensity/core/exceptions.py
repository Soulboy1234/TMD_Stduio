"""Application errors with messages suitable for presentation to users."""


class ThermoDensityError(Exception):
    """Base class for expected application failures."""


class ConfigurationError(ThermoDensityError):
    """The application settings could not be validated."""


class StorageError(ThermoDensityError):
    """Local directories, logs or the database could not be initialized."""
