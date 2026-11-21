"""Errors shared by framework modules and adapters."""


class ConfigError(ValueError):
    pass


class OperationError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status
