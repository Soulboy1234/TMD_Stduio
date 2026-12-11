"""Application errors with messages suitable for presentation to users."""


class ThermoDensityError(Exception):
    """Base class for expected application failures."""


class ConfigurationError(ThermoDensityError):
    """The application settings could not be validated."""


class StorageError(ThermoDensityError):
    """Local directories, logs or the database could not be initialized."""


class ProviderError(ThermoDensityError):
    """An upstream request or response could not be used."""


class DownloadError(ProviderError):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        retry_after: float | None = None,
        endpoint_unavailable: bool = False,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after
        self.endpoint_unavailable = endpoint_unavailable

    def retry_delay(self, backoff: float) -> float:
        return min(60, max(backoff, self.retry_after or 0))


class DataFormatError(ProviderError):
    """A response violates the expected source data contract."""


class DriverError(ThermoDensityError, ValueError):
    """Drivers are unavailable, incompatible or rejected by the quality policy."""


class ModelError(ThermoDensityError):
    """The requested atmospheric model cannot complete the calculation."""


class SimulationCancelled(ThermoDensityError):
    """A global simulation stopped at a cooperative cancellation boundary."""
