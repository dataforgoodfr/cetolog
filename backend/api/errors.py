"""Les refus de l'API. Les lever suffit : `main.py` en fait une réponse HTTP."""

from __future__ import annotations


class ApiError(Exception):
    """`detail` est ce que reçoit l'appelant, avec le code HTTP `code`."""

    code = 500

    def __init__(self, detail: str | dict):
        super().__init__(detail)
        self.detail = detail


class InvalidKey(ApiError):
    code = 401


class NotFound(ApiError):
    code = 404


class Conflict(ApiError):
    """La demande contredit ce qui est déjà enregistré."""

    code = 409


class TooLarge(ApiError):
    code = 413


class WrongFormat(ApiError):
    code = 415


class InvalidRequest(ApiError):
    code = 422


class Unavailable(ApiError):
    """Il manque la base, le stockage, ou le bucket ne répond pas."""

    code = 503
