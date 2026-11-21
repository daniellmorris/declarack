"""HTTP error and request helpers shared by the host and adapter blueprints."""
from flask import request


class ApiError(Exception):
    def __init__(self, message, status=400, **details):
        super().__init__(message)
        self.message, self.status, self.details = message, status, details

def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError("Send a JSON object.")
    return body
