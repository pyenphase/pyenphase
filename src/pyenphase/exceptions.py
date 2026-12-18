"""Enphase Envoy exceptions."""

import json
from typing import Any

import aiohttp


class EnvoyError(Exception):
    """Base class for Envoy exceptions."""


class EnvoyFirmwareCheckError(EnvoyError):
    """
    Exception raised when unable to query the Envoy firmware version.

    - http error when sending request to Envoy
    - Any http status code other then 200 received

    :param status_code: http status code
    :param status: Error status description
    """

    def __init__(self, status_code: int, status: str) -> None:
        self.status_code = status_code
        self.status = status


class EnvoyFirmwareFatalCheckError(EnvoyError):
    """
    Exception raised when we should not retry getting the Envoy firmware version.

    - aiohttp timeout or connection error when sending request to Envoy

    :param status_code: http status code
    :param status: Error status description
    """

    def __init__(self, status_code: int, status: str) -> None:
        self.status_code = status_code
        self.status = status


class EnvoyAuthenticationError(EnvoyError):
    """
    Exception raised when Envoy Authentication fails.

    - When a jwt token authentication failure occurs with the local Envoy.
    - When using token authentication and no cloud credentials or envoy serial are specified
    - When a failure occurs during obtaining a token from the Enlighten cloud

    :param status: Error status description
    """

    def __init__(self, status: str) -> None:
        self.status = status


class EnvoyAuthenticationRequired(EnvoyError):
    """
    Exception raised when authentication hasn't been setup.

    - When communication with Envoy was attempted without setting up authentication.
    - When neither token nor username and/or password are specified during authentication.
    - request returned HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN

    :param status: Error status description
    :param status_code: optional status_code
    """

    def __init__(self, status: str, status_code: int = 0) -> None:
        self.status = status
        self.status_code = status_code
        super().__init__(status)


class EnvoyHTTPStatusError(EnvoyError):
    """
    Exception raised when unable to query the Envoy.

    - HTTP Status of request not in 200 range.

    :param status_code: http status code
    :param status: Error status description
    :param url: failing url
    """

    def __init__(self, status_code: int, url: str) -> None:
        self.status_code = status_code
        self.url = url
        super().__init__(f"HTTP status error {url} {status_code}")


class EnvoyProbeFailed(EnvoyError):
    """Exception raised when the Envoy probe fails."""


class EnvoyCommunicationError(EnvoyError):
    """
    Exception raised when the Envoy communication fails.

    - aiohttp.ClientError error occurs.
    - TimeoutError error occurs

    """


class EnvoyClientClosedError(RuntimeError):
    """
    Exception raised when the :py:class:`pyenphase.Envoy` client
    aiohttp ClientSession is closed.

    """

    # Subclasses RuntimeError for backward compatibility


class EnvoyFeatureNotAvailable(EnvoyError):
    """
    Exception raised when the Envoy feature is not available.

    - When using go on/off grid and ENPOWER feature is not available in Envoy

    """


class EnvoyPoorDataQuality(EnvoyError):
    """
    Exception raised when data identifies known issues.

    - FW 3.x production values all zero at startup

    :param status: Error status description
    """

    def __init__(self, status: str) -> None:
        self.status = status


class EnvoyPartialUpdate(EnvoyCommunicationError):
    """
    Exception raised when update returns partial data.

    - when continue_update mode is enabled
    - and timeouterror occurred for one or more updaters
    - or total allowed time was exceeded and not all data was collected in time

    Envoy.data has been updated, but data records may contain None, {} or an
    inconsistent updater data set for failed updaters.

    """

    status: str  #: Error status description
    result: dict[
        str, Any
    ]  #: Last update result from :py:meth:`~pyenphase.Envoy.last_update_result`

    def __init__(self, status: str, result: dict[str, Any]) -> None:
        self.status = status
        self.result = result
        super().__init__(status)


class EnvoyDeadlineExceeded(TimeoutError):
    """
    Exception raised when request detects deadline for request is passed.

    - when continue_update mode is enabled
    - at the start of the request
    - and current time is beyond deadline specified

    """


ENDPOINT_PROBE_EXCEPTIONS = (
    json.JSONDecodeError,
    aiohttp.ClientError,
    EnvoyHTTPStatusError,
)
