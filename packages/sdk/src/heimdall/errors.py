class HeimdallError(Exception):
    """Base exception for runtime SDK failures."""


class ConfigurationError(HeimdallError):
    pass


class RuntimeApiError(HeimdallError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class RuntimeResolutionError(HeimdallError):
    pass


class RuntimeScopeError(RuntimeResolutionError):
    pass


class ReleaseValidationError(HeimdallError):
    pass


class FlagsmithError(HeimdallError):
    pass
