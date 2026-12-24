"""Enphase Envoy class"""

import logging
import time
from asyncio import CancelledError
from collections import deque
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token
from copy import deepcopy
from dataclasses import replace
from functools import cached_property, partial
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, TypeVar, overload

import aiohttp
import orjson
from awesomeversion import AwesomeVersion
from envoy_utils.envoy_utils import EnvoyUtils
from tenacity import (
    AsyncRetrying,
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    stop_after_delay,
    stop_before_delay,
    wait_random_exponential,
)
from tenacity.stop import StopBaseT
from tenacity.wait import WaitBaseT

from pyenphase.anonymization import anonymize_serials
from pyenphase.models.dry_contacts import DryContactStatus
from pyenphase.models.home import EnvoyInterfaceInformation

from .auth import (
    EnvoyAuth,
    EnvoyLegacyAuth,
    EnvoyTokenAuth,
)
from .const import (
    ANONYMIZATION_ERROR_KEY,
    AUTH_TOKEN_MIN_VERSION,
    DEFAULT_MAX_REQUEST_ATTEMPTS,
    DEFAULT_MAX_REQUEST_DELAY,
    ENDPOINT_URL_HOME,
    FIXTURE_LIST,
    GENERATOR_EXERCISE_DAYS,
    GENERATOR_MODES,
    GENERATOR_SCHEDULE_SETTINGS,
    LOCAL_TIMEOUT,
    MAX_PROBE_REQUEST_ATTEMPTS,
    MAX_PROBE_REQUEST_DELAY,
    URL_ACB_CONFIG,
    URL_DRY_CONTACT_SETTINGS,
    URL_DRY_CONTACT_STATUS,
    URL_GEN_CONFIG,
    URL_GEN_MODE,
    URL_GEN_SCHEDULE,
    URL_GRID_RELAY,
    URL_INVENTORY,
    URL_TARIFF,
    EnvoyOptions,
    RetryElements,
    SupportedFeatures,
)
from .exceptions import (
    EnvoyAuthenticationRequired,
    EnvoyClientClosedError,
    EnvoyCommunicationError,
    EnvoyDeadlineExceeded,
    EnvoyError,
    EnvoyFeatureNotAvailable,
    EnvoyHTTPStatusError,
    EnvoyPartialUpdate,
    EnvoyPoorDataQuality,
    EnvoyProbeFailed,
)
from .firmware import EnvoyFirmware
from .json import json_loads
from .models.common import CommonProperties
from .models.envoy import EnvoyData
from .models.generator import EnvoyGeneratorConfig, EnvoyGeneratorSchedule
from .models.meters import CtType, EnvoyPhaseMode
from .models.tariff import EnvoyStorageMode
from .ssl import NO_VERIFY_SSL_CONTEXT
from .updaters.api_v1_production import EnvoyApiV1ProductionUpdater
from .updaters.api_v1_production_inverters import EnvoyApiV1ProductionInvertersUpdater
from .updaters.base import EnvoyUpdater
from .updaters.device_data_inverters import EnvoyDeviceDataInvertersUpdater
from .updaters.ensemble import EnvoyEnembleUpdater
from .updaters.generator import EnvoyGeneratorUpdater
from .updaters.inventory import EnvoyInventoryUpdater
from .updaters.meters import EnvoyMetersUpdater
from .updaters.production import (
    EnvoyProductionJsonFallbackUpdater,
    EnvoyProductionJsonUpdater,
    EnvoyProductionUpdater,
)
from .updaters.tariff import EnvoyTariffUpdater
from .utilities import (
    client_timeout_as_dict,
    raise_on_client_closed,
    translate_client_closed,
)

_LOGGER = logging.getLogger(__name__)

_ModelT = TypeVar("_ModelT")

UPDATE_HISTORY_SIZE = 60
UPDATE_FAILURE_HISTORY_SIZE = 120

DEFAULT_HEADERS = {
    "Accept": "application/json",
}

UPDATERS: list[type["EnvoyUpdater"]] = [
    EnvoyMetersUpdater,
    EnvoyProductionJsonUpdater,
    EnvoyProductionUpdater,
    EnvoyApiV1ProductionUpdater,
    EnvoyProductionJsonFallbackUpdater,
    EnvoyDeviceDataInvertersUpdater,
    EnvoyApiV1ProductionInvertersUpdater,
    EnvoyEnembleUpdater,
    EnvoyInventoryUpdater,
    EnvoyTariffUpdater,
    EnvoyGeneratorUpdater,
]  #: Ordered list of standard updaters for Envoy data collection


def register_updater(updater: type[EnvoyUpdater]) -> Callable[[], None]:
    """
    Register an updater in the updaters list.

    Registers a callable updater at the end of the updaters list. Probe
    method of the registered updater will be called during Envoy.probe().

    Use the returned callable to remove the registered updater again.

    After registering or removing an updater, use Envoy.probe() to make
    the change effective.

    :param updater: callable of (sub-) class EnvoyUpdater
    :return: callable to remove the updater from the registration list
    """
    UPDATERS.append(updater)

    def _remove_updater() -> None:
        """Callable to remove a prior registered updater."""
        UPDATERS.remove(updater)

    return _remove_updater


def get_updaters() -> list[type[EnvoyUpdater]]:
    """
    Return list of registered updaters.

    Returns current list of registered updaters. Changes
    to the list will not be in effect until
    Envoy.probe() is used.

    :return: list of callable updaters
    """
    return UPDATERS


# signals request() must check if time deadline is not exceeded before executing the request
request_on_deadline: ContextVar[bool] = ContextVar("request_on_deadline", default=False)
# if request on deadline is set, use this value as the deadline, used by update()
request_deadline: ContextVar[float] = ContextVar("request_deadline", default=0.0)
# override for request max_delay
request_max_delay: ContextVar[int | float] = ContextVar("request_max_delay")
# override for request max_attempts
request_max_attempts: ContextVar[int] = ContextVar("request_max_attempts")


class Envoy:
    """Class for communicating with an envoy."""

    def __init__(
        self,
        host: str,
        client: aiohttp.ClientSession | None = None,
        timeout: float | aiohttp.ClientTimeout | None = None,
        v2_acb_mode: bool = True,
        envoy_options: EnvoyOptions = EnvoyOptions(0),
    ) -> None:
        """
        Class for communicating with an envoy.

        Collects solar production data for all Envoy models as of
        firmware 3.9. Depending on model and installed components
        can collect power/energy consumption, battery charge,
        discharge and settings. Supports communication with both
        pre- and post V7 Envoy firmware.

        .. code-block:: python

            envoy = Envoy(host_ip_or_name)
            await envoy.setup()
            await envoy.authenticate(
                username=username,
                password=password,
                token=token
            )
            await envoy.update()
            # ...
            await envoy.close()

        :param host: Envoy DNS name or IP address
        :param client: aiohttp ClientSession not verifying SSL
            certificates, if not specified one will be created. In
            that case call :py:meth:`Envoy.close` before application
            exit.
        :param timeout: aiohttp ClientTimeout to use, if not specified
            10 sec connection and 45 sec read timeouts will be used
            (:any:`LOCAL_TIMEOUT`).
        :param v2_acb_mode: in v3 acb data is not included in inverter data as it
            is (incorrectly) in v2. This may break applications. Use this mode to
            include acb battery data in inverter data. In v3 this defaults to True.
            Use the envoy_option :py:attr:`~pyenphase.const.EnvoyOptions.V2_ACB_MODE` to select
            v2 ACB mode instead. In a future version this parameter will be removed and
            the default will be False if not set in envoy_options.
        :param envoy_options: Options to enable or disable for Envoy data collection.
        """
        # We use our own aiohttp client session so we can disable SSL verification (Envoys use self-signed SSL certs)
        self._timeout = timeout or LOCAL_TIMEOUT
        self._create_client(client)
        self.auth: EnvoyAuth | None = None
        self._host = host
        self._firmware = EnvoyFirmware(self._client, self._host)
        self._supported_features: SupportedFeatures | None = None
        self._updaters: list[EnvoyUpdater] = []
        self._endpoint_cache: dict[str, aiohttp.ClientResponse] = {}
        self.data: EnvoyData | None = None
        self._common_properties: CommonProperties = CommonProperties()
        self._interface_settings: EnvoyInterfaceInformation | None = None
        self._request_max_attempts: int = DEFAULT_MAX_REQUEST_ATTEMPTS
        self._request_max_delay: int = DEFAULT_MAX_REQUEST_DELAY
        self._request_wait_multiplier: float = 2
        self._request_continue_update: bool = False
        self._limit_update_to_delay: bool = False
        self._request_stop_before: bool = False
        self._request_continue_result: int = 0
        self._request_last_attempts: int = 0
        self._request_last_elapsed: float = 0.0
        self._request_last_endpoint: str = ""
        self._request_last_on_deadline: bool = False
        self._envoy_options: EnvoyOptions = envoy_options
        if v2_acb_mode:
            self._envoy_options |= EnvoyOptions.V2_ACB_MODE
        self._utrack = self._update_tracker(self)

    async def setup(self) -> None:
        """
        Initiate Envoy communication by obtaining firmware version.

        Read /info on Envoy, accessible without authentication.
        Instantiates EnvoyFirmware class object. Required to
        decide what authentication to use for sub-sequent Envoy
        communication. Use this method as first step after class instantiation

        Will retry up to :any:`MAX_PROBE_REQUEST_ATTEMPTS` times or
        :any:`MAX_PROBE_REQUEST_DELAY` elapsed at next try, which
        ever comes first.

        :raises EnvoyFirmwareFatalCheckError: if connection or timeout
            failure occurs
        :raises EnvoyFirmwareCheckError: on http errors or any HTTP
            status other then 200
        :raises EnvoyClientClosedError: when aiohttp client is closed
        """
        await self._firmware.setup()
        # force refetch of interface data next time requested
        self._interface_settings = None

    def _create_client(self, client: aiohttp.ClientSession | None) -> None:
        """Create client if not specified and calculate user_client flag."""
        if client is not None:
            self._client = client
        else:
            connector = aiohttp.TCPConnector(ssl=NO_VERIFY_SSL_CONTEXT)
            self._client = aiohttp.ClientSession(connector=connector)  # nosec
        self._user_client = client is not None

    async def close(self) -> None:
        """
        Close the client session created on behalf of the caller.

        If the current client was created on behalf of the caller
        and still open, it is closed. If client was created by caller,
        the existing client is left untouched, caller should close it.

        :return: None
        """
        if not self._user_client and not self._client.closed:
            await self._client.close()

    @property
    def current_client(self) -> aiohttp.ClientSession:
        """Return the client session in use."""
        return self._client

    async def new_client(self, new_client: aiohttp.ClientSession | None = None) -> None:
        """
        Set or Create new client session.

        Use to set a new or replace an existing client session.
        If the current client was created internally on behalf of
        the caller and still open, it is closed and a new one is
        created. This aborts any request still running on it.
        If client was created by caller, the existing client
        is only replaced, not closed.

        If the current active client is specified as new_client,
        the current one is left in place as-is, and not closed
        and replaced.

        :param new_client: aiohttp ClientSession not verifying SSL
            certificates, if not specified, one will be created. In
            that case call :py:meth:`Envoy.close` before application
            exit.

        :raises EnvoyClientClosedError: if specified client is closed
        :return: None
        """
        if new_client is not None and new_client.closed:
            raise EnvoyClientClosedError("Specified client is closed.")

        if new_client is not None and new_client is self._client:
            # if same client as current one we're done
            _LOGGER.debug("Client replaced by itself, leave as is")
            return

        await self.close()

        self._create_client(new_client)
        self._firmware.set_client(self._client)

    async def authenticate(
        self,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
    ) -> None:
        """
        Authenticate to the Envoy based on firmware version.

        If firmware version retrieved in Envoy.setup is < 7 then create DigestAuth using
        passed username and password. Use 'envoy' or 'installer' username and blank password.

        If Firmware is >= 7 create JWT Token based authorization. If token is passed, use
        it for authorization. If no token is passed, username and password should be
        Enlighten Cloud credentials to obtain a token. Validate the token with the local Envoy.

        :param username: Enligthen Cloud username or local Envoy username, defaults to None
        :param password: Enligthen Cloud password or local Envoy password, defaults to None
        :param token: Token to use with authentication, defaults to None
        :raises EnvoyAuthenticationRequired: Authentication failed with the local Envoy,
            provided token is expired or no token could be obtained from Enlighten cloud
            due to error or missing parameters.
        """
        if self._firmware.version < AUTH_TOKEN_MIN_VERSION:
            # Envoy firmware using old envoy/installer authentication
            _LOGGER.debug(
                "FW: %s, Authenticating to Envoy using envoy/installer authentication",
                self._firmware.version,
            )
            full_serial = self._firmware.serial
            if not username or username == "installer":
                username = "installer"
                password = EnvoyUtils.get_password(full_serial, username)
            elif username == "envoy" and not password:
                # The default password for the envoy user is the last 6 digits of the serial number
                assert full_serial is not None, "Serial must be set"  # nosec
                password = full_serial[-6:]

            if username and password:
                self.auth = EnvoyLegacyAuth(self.host, username, password)

        else:
            # Envoy firmware using new token authentication
            _LOGGER.debug(
                "FW: %s, Authenticating to Envoy using token authentication",
                self._firmware.version,
            )
            if token or (username and password):
                # Always pass all the data to the token auth class, even if some of it is None
                # so that we can refresh the token if needed
                self.auth = EnvoyTokenAuth(
                    self.host,
                    cloud_username=username,
                    cloud_password=password,
                    envoy_serial=self._firmware.serial,
                    token=token,
                )

        if not self.auth:
            _LOGGER.error(
                "You must include username/password or token to authenticate to the Envoy."
            )
            raise EnvoyAuthenticationRequired("Could not setup authentication object.")

        await self.auth.setup(self._client)

    @retry(
        retry=retry_if_exception_type(
            (
                aiohttp.ClientError,
                TimeoutError,
            )
        ),
        wait=wait_random_exponential(multiplier=2, max=5),
        stop=stop_after_delay(MAX_PROBE_REQUEST_DELAY)
        | stop_after_attempt(MAX_PROBE_REQUEST_ATTEMPTS),
        reraise=True,
    )
    async def probe_request(self, endpoint: str) -> aiohttp.ClientResponse:
        """
        Make a probe request to the Envoy.

        Probe requests are intended for use during initial
        search of available features in the Envoy. For regular
        data retrieval, use the :py:meth:`pyenphase.Envoy.request`
        or :py:meth:`pyenphase.Envoy.update` methods. Sends GET
        request to endpoint on Envoy and returns the response.

        Probe retries on client connection issues or timeouts.
        Will retry up to :any:`MAX_PROBE_REQUEST_ATTEMPTS` times
        or :any:`MAX_PROBE_REQUEST_DELAY` sec elapsed at next try,
        which ever comes first.

        :param endpoint: Envoy Endpoint to access, start with leading /.
        :raises EnvoyAuthenticationRequired: if no prior authentication
            was completed or HTTP status 401 or 404 is returned
        :raises EnvoyClientClosedError: when aiohttp client is closed
        :return: request response.
        """
        return await self._request(endpoint)

    async def request(
        self,
        endpoint: str,
        data: dict[str, Any] | None = None,
        method: str | None = None,
    ) -> aiohttp.ClientResponse:
        """
        Make a request to the Envoy.

        Send GET or POST request to the Envoy. Defaults to a GET request,
        specify a data dictionary to perform a POST request. Only specify
        the endpoint path in the Envoy, HTTP type and Envoy address are
        prepended to form full URL based on authentication method.

        Request retries requests on client connection issues or timeouts.
        See the :any:`retry_policies_doc` documentation for details how
        retries are, and can be, used to tailor request behavior to your needs.
        Use :py:meth:`~pyenphase.Envoy.set_retry_policy`
        to configure retry settings.

        :param endpoint: Envoy Endpoint to access, must start with leading /
        :param data: optional data dictionary to send to the Envoy.
            Defaults to none, if none a GET request is issued.
        :param method: HTTP method to use when sending data dictionary,
            if none and data is specified, POST is used.
        :raises EnvoyAuthenticationRequired: if no prior authentication
            was completed or HTTP status 401 or 404 is returned
        :raises aiohttp.ClientError: on communication errors once retries are exhausted
        :raises TimeoutError: on timeouts once retries are exhausted
        :raises EnvoyDeadlineExceeded: if on deadline and deadline is exceed at start of request
        :raises EnvoyClientClosedError: when aiohttp client is closed
        :return: request response.
        """
        self._request_last_attempts = 0
        self._request_last_elapsed = 0
        self._request_last_endpoint = endpoint
        self._request_last_on_deadline = request_on_deadline.get()

        max_delay: int | float = (
            original_delay := request_max_delay.get(self._request_max_delay)
        )
        max_attempts: int = request_max_attempts.get(self._request_max_attempts)

        now = time.monotonic()
        # if update set request_on_deadline then make sure
        # we don't exceed it. for internal use by update only
        # to catch overall timeout for updaters with multiple requests
        if request_on_deadline.get(False) and (request_deadline.get() > 0.0):
            max_delay = min(
                request_deadline.get() - now,
                original_delay,
            )
            _LOGGER.debug(
                "Request with deadline for %s, available time: %s of %s",
                endpoint,
                round(max_delay, 1),
                original_delay,
            )
            if max_delay <= 0.0:
                raise EnvoyDeadlineExceeded(
                    f"Request max time expired at {max_delay} of {original_delay}"
                )

        stop_policy: StopBaseT = (
            stop_after_delay(max_delay) | stop_after_attempt(max_attempts)
            if not self._request_stop_before
            else stop_before_delay(max_delay) | stop_after_attempt(max_attempts)
        )
        wait_policy: WaitBaseT = wait_random_exponential(
            multiplier=self._request_wait_multiplier, max=5
        )

        async for attempt in AsyncRetrying(
            wait=wait_policy,
            stop=stop_policy,
            retry=retry_if_exception_type(
                (
                    aiohttp.ClientError,
                    TimeoutError,
                )
            ),
            reraise=True,
            before_sleep=before_sleep_log(_LOGGER, logging.DEBUG),
        ):
            with attempt:
                result = await self._request(endpoint, data, method)
            self._request_last_attempts = attempt.retry_state.attempt_number
            self._request_last_elapsed = attempt.retry_state.seconds_since_start
        return result

    def set_retry_policy(
        self,
        *,
        timeout: float | aiohttp.ClientTimeout | None = None,
        max_delay: int | None = None,
        max_attempts: int | None = None,
        wait_multiplier: float | None = None,
        stop_before: bool | None = None,
        continue_update: bool | None = None,
        limit_update_to_delay: bool | None = None,
    ) -> dict[str, Any]:
        """
        Set :py:meth:`pyenphase.Envoy.request` and
        :py:meth:`~pyenphase.Envoy.update` retry parameters.

        See the :any:`retry_policies_doc` documentation for details how
        set_retry_policy can be used to tune request retrying to your needs.

        Call without parameters to obtain current retry settings.

        .. code-block:: python

            print (envoy.set_retry_policy())

            {
                'timeout': ClientTimeout(
                    total=45.0,
                    connect=10.0,
                    sock_read=45.0,
                    sock_connect=None,
                    ceil_threshold=5
                ),
                'max_attempts': 6,
                'max_delay': 150,
                'wait_multiplier': 2,
                'stop_before': False,
                'continue_update': False,
                'limit_update_to_delay': False
            }

        Note that the timeout element may hold an aiohttp.ClientTimeout,
        which the standard json module cannot serialize.

        :param timeout: aiohttp ClientTimeout to use. Optional, if not specified
            , setting is not changed. Default setting for each instantiated Envoy
            is 10 sec connection and 45 sec read timeouts
            (:py:attr:`~pyenphase.const.LOCAL_TIMEOUT`).
        :param max_delay: time in seconds allowed to elapse since first request, after
            which no additional request is attempted. Optional, if not specified,
            setting is not changed. Default setting for each instantiated Envoy is
            :py:attr:`~pyenphase.const.DEFAULT_MAX_REQUEST_DELAY`. See the
            :any:`retry_policies_doc` documentation for further details.
        :param max_attempts: maximum attempts, after which no more requests
            are attempted. Optional, if not specified, setting is not changed.
            Default setting for each instantiated Envoy is
            :py:attr:`~pyenphase.const.DEFAULT_MAX_REQUEST_ATTEMPTS`.
        :param wait_multiplier: value to increase upper limit of the random wait
            time between retry attempts. First upper limit is the multiplier value
            which then grows using multiplier * (2 ^ (attempt_number - 1)) to a
            maximum of 5. Optional, if not specified, setting is not changed.
            Default setting for each instantiated Envoy is 2. Set to zero to
            disable waits between retries.
        :param stop_before: When set, account for inserted wait time between retries
            when checking if next retry is within allowed time.  Optional, if not
            specified, setting is not changed. Default setting is False, next retry
            may start if the end of previous try is within allowed time, even if it
            would actually start after the allowed time.
            See the :any:`retry_policies_doc` documentation for further details.
        :param continue_update: flag to allow :py:meth:`pyenphase.Envoy.update`
            continue with next endpoint on timeouts.  Optional,  if not specified,
            setting is not changed. Default setting for each instantiated Envoy is
            False. See the :any:`retry_policies_doc` documentation for further details.
        :param limit_update_to_delay: flag for :py:meth:`pyenphase.Envoy.update`
            use max_delay time as time limit for overall update instead as time limit
            for individual requests. Is only effective if `continue_update' is also set.
            Optional,  if not specified, setting is not changed. Default setting for
            each instantiated Envoy is False. See the :any:`retry_policies_doc`
            documentation for further details.
        :returns: dict with resulting retry settings
        """
        if timeout is not None:
            self._timeout = timeout
        if max_attempts is not None:
            self._request_max_attempts = max_attempts
        if max_delay is not None:
            self._request_max_delay = max_delay
        if wait_multiplier is not None:
            self._request_wait_multiplier = wait_multiplier
        if stop_before is not None:
            self._request_stop_before = stop_before
        if continue_update is not None:
            self._request_continue_update = continue_update
        if limit_update_to_delay is not None:
            self._limit_update_to_delay = limit_update_to_delay
        _LOGGER.debug(
            "Request retries set to timeout: %s, max_attempts: %s, max_delay: %s, wait_multiplier: %s, stop_before %s,  continue_update: %s, limit_update_to_delay: %s",
            self._timeout,
            self._request_max_attempts,
            self._request_max_delay,
            self._request_wait_multiplier,
            self._request_stop_before,
            self._request_continue_update,
            self._limit_update_to_delay,
        )
        return {
            RetryElements.TIMEOUT.value: self._timeout,
            RetryElements.MAX_ATTEMPTS.value: self._request_max_attempts,
            RetryElements.MAX_DELAY.value: self._request_max_delay,
            RetryElements.WAIT_MULTIPLIER.value: self._request_wait_multiplier,
            RetryElements.STOP_BEFORE.value: self._request_stop_before,
            RetryElements.CONTINUE_UPDATE.value: self._request_continue_update,
            RetryElements.LIMIT_UPDATE_TO_DELAY.value: self._limit_update_to_delay,
        }

    @property
    def last_request_statistics(self) -> dict[str, Any]:
        """
        Return statistics of last request call.

        Returns retry information on last executed
        :py:meth:`pyenphase.Envoy.request` method. Provides
        information on retry endpoint, attempts and elapsed time.

            - "endpoint": str,
            - "attempt_number": int,
            - "delay_since_first_attempt": float
            - "on_deadline": bool,


        :return: dict

        """
        return {
            "endpoint": self._request_last_endpoint,
            "attempt_number": self._request_last_attempts,
            "delay_since_first_attempt": self._request_last_elapsed,
            "on_deadline": self._request_last_on_deadline,
        }

    async def _request(
        self,
        endpoint: str,
        data: dict[str, Any] | None = None,
        method: str | None = None,
    ) -> aiohttp.ClientResponse:
        """
        Make a request to the Envoy.

        If data is specified use POST or specified method to
        send data dictionary as json string to the endpoint.
        If no data is specified use GET request. Return the response.

        :param endpoint: Envoy Endpoint to access, start with leading /
        :param data: data dictionary to send to the Envoy, defaults to None
        :param method: method to use to send data dictionary,
            POST if none, only used for data send
        :raises EnvoyAuthenticationRequired: if no prior authentication
            was completed or HTTP status 401 or 404 is returned
        :raises EnvoyClientClosedError: when aiohttp client is closed
        :return: request response
        """
        if self.auth is None:
            raise EnvoyAuthenticationRequired(
                "You must authenticate to the Envoy before making requests."
            )

        url = self.auth.get_endpoint_url(endpoint)
        debugon = _LOGGER.isEnabledFor(logging.DEBUG)
        raise_on_client_closed(self._client, endpoint)
        if debugon:
            request_start = time.monotonic()

        # Set up middleware from auth
        middlewares = (self.auth.auth,) if self.auth.auth else None

        # not using redirects to avoid following 301s to error pages on missing
        # end points and lots of extra requests
        if data:
            if debugon:
                _LOGGER.debug(
                    "Sending %s to %s with data %s",
                    method or "POST",
                    url,
                    orjson.dumps(data),
                )
            with translate_client_closed(self._client):
                response = await self._client.request(
                    method or "POST",
                    url,
                    headers={**DEFAULT_HEADERS, **self.auth.headers},
                    timeout=self._timeout,
                    data=orjson.dumps(data),
                    middlewares=middlewares,
                    allow_redirects=False,
                )
        else:
            _LOGGER.debug("Requesting %s with timeout %s", url, self._timeout)
            with translate_client_closed(self._client):
                response = await self._client.get(
                    url,
                    headers={**DEFAULT_HEADERS, **self.auth.headers},
                    timeout=self._timeout,
                    middlewares=middlewares,
                    allow_redirects=False,
                )

        status_code = response.status
        if status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            content = await response.read()
            _LOGGER.debug(
                "Authentication failed for %s with status %s: %s",
                url,
                status_code,
                content[:500] if content else "No content",
            )
            raise EnvoyAuthenticationRequired(
                f"Authentication failed for {url} with status {status_code}, "
                "please check your username/password or token.",
                status_code,
            )

        # show all responses centrally when in debug
        if debugon:
            request_end = time.monotonic()
            content_type = response.headers.get("content-type")
            _LOGGER.debug(
                "Request reply in %s sec from %s status %s: %s %s",
                round(request_end - request_start, 1),
                url,
                status_code,
                content_type,
                await response.read(),  # Use the actual content bytes
            )

        return response

    async def interface_settings(self) -> EnvoyInterfaceInformation | None:
        """
        Returns Envoy active interface information.

        Returned data includes interface mac, interface type, software
        build date, configured timezone and DHCP settings

        This data is sourced from the /home endpoint which is a slower
        responding endpoint with some potential overhead on the Envoy.
        For this reason, as well as the fact that the data is static,
        it will only be fetched one time when called first time and
        cached internally. Subsequent calls will be fulfilled from the cache.
        A call to envoy.setup() will invalidate the cached data and
        result in a one-time read from Envoy upon next call.

        :return: Interface details or None if error

        """
        if not self._interface_settings:
            try:
                home_json = await self._json_request(
                    end_point=ENDPOINT_URL_HOME, data=None
                )
                self._interface_settings = EnvoyInterfaceInformation.from_api(home_json)
            except EnvoyError as exc:
                _LOGGER.debug("Failure getting interface information %s", exc)
        return self._interface_settings

    async def inventory_scan(self) -> dict[str, str]:
        """
        Return the running firmware of each active inverter and AC Battery.

        Reads /inventory.json?deleted=1. Logs a failed request or an unusable
        reply at debug level and returns an empty dictionary.

        :raises EnvoyClientClosedError: when aiohttp client is closed
        :return: firmware keyed by serial number
        """
        firmware: dict[str, str] = {}
        try:
            inventory = await self._json_request(URL_INVENTORY, None)
            for item in inventory:
                if item.get("type") not in ("PCU", "ACB"):
                    continue
                for device in item.get("devices", []):
                    # admin_state 0 marks a decommissioned device
                    if (
                        isinstance(device, dict)
                        and device.get("admin_state") != 0
                        and (serial := device.get("serial_num"))
                        and (version := device.get("img_pnum_running"))
                    ):
                        firmware[str(serial)] = version
        except (EnvoyError, AttributeError, TypeError) as exc:
            _LOGGER.debug("Failure getting inventory firmware %s", exc)
            return {}
        return firmware

    @property
    def host(self) -> str:
        """Return the Envoy host specified at initialization."""
        return self._host

    @property
    def firmware(self) -> AwesomeVersion:
        """Return the Envoy firmware version as read from the Envoy."""
        return self._firmware.version

    @property
    def part_number(self) -> str | None:
        """Return the Envoy part number as read from the Envoy."""
        return self._firmware.part_number

    @property
    def serial_number(self) -> str | None:
        """Return the Envoy serial number as read from the Envoy."""
        return self._firmware.serial

    @property
    def is_metered(self) -> bool:
        """Return the Envoy imetered info as read from the Envoy."""
        return self._firmware.is_metered

    @property
    def supported_features(self) -> SupportedFeatures:
        """Return the mask of Envoy supported features as established during Probe."""
        assert self._supported_features is not None, "Call setup() first"  # nosec
        return self._supported_features

    @property
    def phase_count(self) -> int:
        """Return the number of configured phases for CT meters as read from the Envoy."""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.phase_count

    @property
    def active_phase_count(self) -> int:
        """Return the number of actual reported phases in Envoy production/consumption report."""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.active_phase_count

    @property
    def ct_meter_count(self) -> int:
        """Return the number of configured current transformers (CT) as read from the Envoy"""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.ct_meter_count

    @overload
    def _meter_type(self, *types: CtType) -> CtType | None: ...

    @overload
    def _meter_type(self, *types: str) -> str | None: ...

    def _meter_type(self, *types: CtType | str) -> CtType | str | None:
        """Return if ct meter type is installed."""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        if not self._common_properties.meter_types:
            return None
        for type in types:
            if type in self._common_properties.meter_types:
                return type
        return None

    @property
    def consumption_meter_type(self) -> CtType | None:
        """
        Return the type of consumption ct meter installed (total
        or net-consumption or None) as read from the Envoy.
        """
        return self._meter_type(CtType.NET_CONSUMPTION, CtType.TOTAL_CONSUMPTION)

    @property
    def production_meter_type(self) -> CtType | None:
        """
        Return the type of production ct meter installed
        (Production or None) as read from the Envoy.
        """
        return self._meter_type(CtType.PRODUCTION)

    @property
    def storage_meter_type(self) -> CtType | None:
        """Return the type of storage ct meter installed (Storage or None) as read from the Envoy."""
        return self._meter_type(CtType.STORAGE)

    @overload
    def meter_type(self, meter_type: CtType) -> CtType | None: ...

    @overload
    def meter_type(self, meter_type: str) -> str | None: ...

    def meter_type(self, meter_type: CtType | str) -> CtType | str | None:
        """Return the type of ct meter installed as read from the Envoy."""
        return self._meter_type(meter_type)

    @property
    def ct_meter_list(self) -> list[CtType | str]:
        """Return the list of configured current transformers (CT) as read from the Envoy"""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.meter_types

    @property
    def phase_mode(self) -> EnvoyPhaseMode | None:
        """Return the phase mode configured for the CT meters (single, split or three) as read from the Envoy."""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.phase_mode

    @property
    def acb_count(self) -> int:
        """Return the number of reported ACB batteries in Production storage report section."""
        assert self._common_properties is not None, "Call setup() first"  # nosec
        return self._common_properties.acb_batteries_reported

    @cached_property
    def envoy_model(self) -> str:
        """
        Return Envoy model description.

        Describes the Envoy model based on properties found.

        - if 2 or more phases found or at least 1 ct is found:
        - -  phase count
        - -  phase mode
        - if CT found, type of CTs

        Example: "Envoy, phases: 2, phase mode: split, net-consumption CT, production CT"

        :return: String describing the Envoy model and features.
        """
        model = "Envoy"

        # if CT and more then 1 phase add phase count to model
        ct_count = self.ct_meter_count
        phase_count = self.phase_count
        if phase_count > 1 or ct_count > 0:
            model = f"{model}, phases: {phase_count}"

            # Add phase mode to model
            phase_mode = self.phase_mode
            model = f"{model}, phase mode: {phase_mode}"

        for ct_type in self.ct_meter_list:
            model = f"{model}, {ct_type} CT"

        return model

    async def _make_cached_request(
        self,
        request_func: Callable[[str], Awaitable[aiohttp.ClientResponse]],
        endpoint: str,
    ) -> aiohttp.ClientResponse:
        """Make a cached request."""
        if cached_response := self._endpoint_cache.get(endpoint):
            return cached_response
        response = await request_func(endpoint)
        if response.status == 200:
            self._endpoint_cache[endpoint] = response
        return response

    async def probe(self) -> None:
        """
        Probe for Envoy model and supported features.

        For each updater in the list of updaters returned by get_updaters,
        execute the probe() method. Build and store a list of updaters to use,
        containing updaters for which the probe() method does return at least 1
        supported feature. Store the map of all returned supported features.

        An updaters probe method should determine if the data for the specific
        updater scope is available or not. If so, the updaters update() method will
        be used during data collection.

        Probe should be used only once, after setup and authorization at the start of
        the communication. The update() method will call probe if not done prior.

        :raises EnvoyProbeFailed: if no solar production data can be found on the Envoy.
            Solar production data is available in all Envoy models.
        :raises EnvoyClientClosedError: when aiohttp client is closed
        """
        supported_features = SupportedFeatures(0)
        updaters: list[EnvoyUpdater] = []
        version = self._firmware.version
        metered = self.is_metered
        envoy_options = self._envoy_options
        self._endpoint_cache.clear()
        cached_probe = partial(self._make_cached_request, self.probe_request)
        cached_request = partial(self._make_cached_request, self.request)
        self._common_properties.reset_probe_properties(
            is_metered=metered, envoy_options=envoy_options
        )

        for updater in get_updaters():
            klass = updater(
                version, cached_probe, cached_request, self._common_properties
            )
            if updater_features := await klass.probe(supported_features):
                supported_features |= updater_features
                updaters.append(klass)

        # in NO_SOLAR mode we run without solar production e.g. only with batteries
        if (
            not supported_features & SupportedFeatures.PRODUCTION
            and EnvoyOptions.NO_SOLAR not in envoy_options
        ):
            raise EnvoyProbeFailed("Unable to determine production endpoint")

        self._updaters = updaters
        self._supported_features = supported_features

    def _validate_update(self, data: EnvoyData) -> None:
        """
        Perform some overall validation checks and raise for issues.

        Envoy data returned can be impacted by the state of the Envoy. This
        validates searches for known cases and rules the data as invalid.
        INtention is to avoid false data reported and have it rather signalled
        as poor quality.

        - Envoy firmware v3 starts communicating before all data is established
            and sends zero values for solar production during first minutes
            after startup. Signal poor data quality as long as all values are 0.

        :param data: Envoy data
        :raises EnvoyPoorDataQuality: data was deemed invalid based on specific quality tests
        """
        if self._firmware.version.major == "3" and data.system_production:
            # FW R3.x will return status 200 with all zeros right after startup
            # where never versions return status 503 to signal not ready yet
            # raise error to avoid inserting zero's in historical series.
            production = data.system_production
            if (
                production.watts_now
                + production.watt_hours_today
                + production.watt_hours_last_7_days
                + production.watt_hours_lifetime
            ) == 0:
                self._utrack.err(
                    message="Poor Data Quality: FW 3.x production all zero at startup"
                )
                raise EnvoyPoorDataQuality(
                    "Data rejected on rule: "
                    f"FW 3.x production all zero at startup ({self._firmware.version})."
                )

    async def update(
        self,
        *,
        max_delay: int | None = None,
        max_attempts: int | None = None,
        continue_update: bool | None = None,
        limit_update_to_delay: bool | None = None,
    ) -> EnvoyData:
        """
        Read data from Envoy.

        For each updater in the list of established updaters during probe(),
        execute the update() method to collect current data from the Envoy.
        If probe was never executed, it will be executed first.

        Update uses the :py:meth:`~pyenphase.Envoy.request` method internally
        to collect the data from the Envoy. See the :any:`retry_policies_doc`
        documentation for details how retries are and can used to tailor update
        behavior to your needs. Use :py:meth:`~pyenphase.Envoy.set_retry_policy`
        to configure retry settings.

        :Note: when using update() as a first discovery after a Probe call or with the Probe
            called from it, do not use :py:meth:`continue_update() <pyenphase.Envoy.set_retry_policy>`
            enabled, as there is no way to distinguish between unavailable endpoints and endpoints
            that temporarily timed-out. Both will have `None` or `{}` in their data records.

        The parameters allow a one time override for the retry policy settings as set
        by :py:meth:`~pyenphase.Envoy.set_retry_policy` or default. See
        the :any:`retry_policies_doc` documentation for details.

        :param max_delay: optional, one time override value in seconds for max_delay setting.
        :param max_attempts: optional, one time override value for max_attempts setting.
        :param continue_update: optional,  one time override for continue_update mode use.
        :param limit_update_to_delay: optional, one time override for limit_update_to_delay mode use.
            Only effective if continue_update is enabled.
        :raises EnvoyCommunicationError: when aiohttp network or communication error occurs.
        :raises EnvoyHTTPStatusError: when HTTP status is not 2xx.
        :raises EnvoyClientClosedError: when aiohttp client is closed
        :raises EnvoyPartialUpdate: when in continue_update mode and timeouterror occurred
            for one or more updaters or total allowed time was exceeded and not all data
            was collected in time. Error data contains last_update_result and partial data.
        :return: Collected Envoy data
        """
        # update uses _update_tracker to collect call results. Start
        # a new result collection with user overrides for retry policies.
        self._utrack.start(
            max_delay=max_delay,
            max_attempts=max_attempts,
            continue_update=continue_update,
            limit_update_to_delay=limit_update_to_delay,
        )

        # code encapsulated in try to let _update_track
        # append to failure history when raising
        try:
            # Some of the updaters use the same endpoint
            # so we cache the 200 responses for each update
            # cycle to not make duplicate requests
            self._endpoint_cache.clear()

            # if probe never ran or failed finding anything, retry probe
            if not self._supported_features:
                try:
                    await self.probe()
                except (Exception, CancelledError) as err:
                    # register probe error in last result
                    self._utrack.err("Probe", err)
                    raise

            data = EnvoyData()

            # Now any needed probe is done prepare the collect
            self._utrack.updater_loop_prep()

            for updater in self._updaters:
                # let _update_tracker start its logic
                self._utrack.updater_start(updater)
                try:
                    await updater.update(data)
                    # change status to done
                    self._utrack.updater_done()

                except (
                    TimeoutError,
                    aiohttp.ClientError,
                ) as err:
                    # register errors in results and verify raise
                    if self._utrack.raise_or_continue(err):
                        raise EnvoyCommunicationError(self._utrack.err_msg) from err

                except (Exception, CancelledError) as err:
                    # always raise, register error in updater last result
                    self._utrack.raise_or_continue(err)
                    raise

                finally:
                    self._utrack.loop_cleanup()

                if self._utrack.loop_exit():
                    # update status as one more updater is done
                    # in continue_update with limit_update_to_delay
                    # mode check time and break if expired
                    break

            if not self._utrack.loop_evaluate():
                # all updaters done, raise if all updaters timed out
                raise EnvoyCommunicationError(self._utrack.err_msg)

            self._validate_update(data)

            if not self._utrack.end():
                # evaluate overall status, raise if in continue_update
                # mode and only partial data
                raise EnvoyPartialUpdate(
                    "Partial update, not all data was updated.",
                    self.last_update_result,
                    data,
                )
            self.data = data

        except (Exception, CancelledError):
            # only to append update result to failure history
            self._utrack.abort()
            raise

        return data

    class _update_tracker:
        """
        Class to let :py:meth:`~pyenphase.Envoy.update` method track results.

        Collects timing, error and progress information on an update call.
        Keeps results of last 60 calls and results of last 120 calls. These
        are available through :py:meth:`~pyenphase.Envoy.diagnostics` with
        the `update_history` and `update_failure_history`. The last call
        results are accessible using :py:meth:`~pyenphase.Envoy.last_update_status`.

        _update_tracker is a matching model to update, they have similar
        stages. Update drives _update_tracker with each step it takes by
        using the _update_tracker calls. These calls trigger _update_tracker
        to collect the data for the stage. _update_tracker does not raise errors,
        but has calls that update uses to evaluate if an error should be raised.
        _update_tracker does the evaluation of the continue_update state. The
        results of that evaluation may signal update to raise.

        :param envoy: the Envoy class instance to access parent data
        """

        def __init__(self, envoy: Any):
            self._envoy: Envoy = envoy
            self._failure_history: deque[dict[str, Any]] = deque(
                maxlen=UPDATE_FAILURE_HISTORY_SIZE
            )
            self._history: deque[dict[str, Any]] = deque(maxlen=UPDATE_HISTORY_SIZE)
            self._update_result: dict[str, Any] = {}

            self.max_delay: int | float
            self.max_attempts: int = 0
            self.continue_update: bool = False
            self.update_on_deadline: bool = False
            self.coverage: int = 0

            self.update_start: float = 0
            self.previous_done_at: float = 0
            self.dead_line: int | float = 0
            self.dead_lined: str = ""
            self.updaters_count = 0
            self.updaters_started = 0
            self.updaters_successful = 0
            self.updaters_timed_out = 0

            self._token_on_deadline: Token[Any]
            self._token_deadline: Token[Any]
            self._token_max_delay: Token[Any]
            self._token_max_attempts: Token[Any]
            self._track_updater: dict[str, Any] = {}
            self._updater: str = ""

            self.done_at: float = 0

            self.success: bool = False
            self.partial: bool = False
            self.all_timed_out: bool = False

        @property
        def update_history(self) -> list[dict[str, Any]]:
            """
            Return last 60 :py:meth:`~pyenphase.Envoy.update` call
            results. See :py:meth:`~pyenphase.Envoy.last_update_status`
            for description of data returned for each entry. The list
            starts fresh at each Envoy instantiation. If the list
            size exceeds 60, results of oldest call is dropped.

            :return: list with update results
            """
            return deepcopy(list(self._history))

        @property
        def failure_history(self) -> list[dict[str, Any]]:
            """
            Return last 120 failed :py:meth:`~pyenphase.Envoy.update` call
            results. See :py:meth:`~pyenphase.Envoy.last_update_status`
            for description of data returned for each entry. The list
            starts fresh at each Envoy instantiation. If the list
            size exceeds 120, results of oldest call is dropped.

            :return: list with update results
            """
            return deepcopy(list(self._failure_history))

        def start(
            self,
            *,
            max_delay: int | None = None,
            max_attempts: int | None = None,
            continue_update: bool | None = None,
            limit_update_to_delay: bool | None = None,
        ) -> None:
            """
            Initialize tracking of a new update call.

            - Set the overrides for the retry_policy settings
            - Initializes the result stores and starting values

            Updates passes its override params when calling it at the start

            :param max_delay: optional, one time override value in seconds for max_delay setting.
            :param max_attempts: optional, one time override value for max_attempts setting.
            :param continue_update: optional,  one time override for continue_update mode use.
            :param limit_update_to_delay: optional, one time override for limit_update_to_delay mode use.
                Only effective if continue_update is enabled.
            """
            # collect retry policy values to use
            self.max_delay = (
                self._envoy._request_max_delay if max_delay is None else max_delay
            )
            self.max_attempts = (
                self._envoy._request_max_attempts
                if max_attempts is None
                else max_attempts
            )
            self.continue_update = (
                self._envoy._request_continue_update
                if continue_update is None
                else continue_update
            )
            self.update_on_deadline = (
                self._envoy._limit_update_to_delay
                if limit_update_to_delay is None
                else limit_update_to_delay
            )
            # start new resilts store
            self.update_result: dict[str, Any] = {
                "success": False,
                "partial": False,
                "coverage": 0,
                "started": time.time(),
                "continue_update": self.continue_update,
                "updaters": {},
                "settings": self._envoy.set_retry_policy(),
            }
            # add overrides to the settings information
            self.update_result["settings"].update(
                {
                    RetryElements.TIMEOUT.value: client_timeout_as_dict(
                        self._envoy._timeout
                    ),
                    RetryElements.MAX_ATTEMPTS.value: self.max_attempts,
                    RetryElements.MAX_DELAY.value: self.max_delay,
                    RetryElements.CONTINUE_UPDATE.value: self.continue_update,
                    RetryElements.LIMIT_UPDATE_TO_DELAY.value: self.update_on_deadline,
                }
            )
            # add new entry to update history buffer
            self._history.append(self.update_result)
            # preset to start values
            self.coverage = 0
            self.success = False
            self.partial = False
            self.all_timed_out = False

        def updater_loop_prep(self) -> None:
            """
            Prepare collection starting values. This
            parts executes after any Probe is done so
            count of updaters is established.

            """
            self.update_start = self.previous_done_at = time.monotonic()
            self.dead_line = self.max_delay + self.update_start
            self.dead_lined = ""
            self.updaters_count = len(self._envoy._updaters)
            self.updaters_started = 0
            self.updaters_successful = 0
            self.updaters_timed_out = 0
            # initial not-started for each updater
            self.update_result["updaters"].update(
                {
                    type(updater).__name__: {
                        "status": "not-started",
                        "log": "not-started",
                    }
                    for updater in self._envoy._updaters
                }
            )

        def updater_start(self, updater: EnvoyUpdater) -> None:
            """
            Register updater as tracked one to be started, right before it's update is called.

            :param updater: updater that will be called
            """
            self._updater = type(updater).__name__

            # prepare the contextVars that will pass the retry policy
            # settings to request method. It's the updater that calls
            # request, not us, so we use contectVars.
            self._token_on_deadline = request_on_deadline.set(
                self.continue_update and self.update_on_deadline
            )
            self._token_deadline = request_deadline.set(
                self.dead_line
                if (self.continue_update and self.update_on_deadline)
                else 0
            )
            self._token_max_delay = request_max_delay.set(self.max_delay)
            self._token_max_attempts = request_max_attempts.set(self.max_attempts)

            # track this one from here on
            self.track_updater = self.update_result["updaters"][self._updater]
            self.updaters_started += 1
            self.track_updater.update(
                {"log": f"{self._updaters_count_log}", "status": "started"}
            )

        def updater_done(self) -> None:
            """Register active updater as successfully done."""
            self.updaters_successful += 1
            self.track_updater.update(
                {"log": f"{self._updaters_count_log}", "status": "done"}
            )

        def raise_or_continue(self, err: BaseException) -> bool:
            """
            Evaluate error, confirm error should raise or not.

            In default, non continue_update, mode, all errors
            should raise. When in continue_update mode, timeouts
            may be ignored and not raised.

            Record error information in update status.

            :param err: error caught that needs to be evaluated
            :return: True to raise and False to continue
            """
            should_raise: bool = False
            if isinstance(err, EnvoyDeadlineExceeded):
                # signal from request it found time expired
                # at start of a request. This may occur if
                # an updater uses multiple request and one is slow
                # or an updater runs late in series were timeouts
                # happened already.
                self.updaters_timed_out += 1
                error = f"{type(err).__name__} {err!s}"
                status = "deadline"
            elif isinstance(err, TimeoutError):
                # timeout reraised by request after retries
                # are exhausted by attempts or time
                self.updaters_timed_out += 1
                error = f"Timeout {err!s}"
                status = "timeout"
            elif isinstance(err, aiohttp.ClientError):
                # clienterror reraised by request after retries
                # are exhauseted by attempts or time
                error = f"aiohttp ClientError {err!s}"
                status = "error"
                should_raise = True
            else:
                # any other error to register and reraise
                error = f"{type(err).__name__} {err!s}"
                status = "error"
                should_raise = True
            # update the updater results
            self.track_updater.update(
                {
                    "status": status,
                    "error": error,
                    "log": f"failed, {self._result}",
                }
            )
            # update overall results
            self.update_result.update({"error": error})

            # signal raise if not in continue_update mode
            # or if error must raise anyhow
            if not self.continue_update or should_raise:
                self.update_result.update({"error": error})
                return True

            return False

        def loop_cleanup(self) -> None:
            """Cleanup in finally stage of try inside loop."""
            # reset contextVars set in loop prep
            request_on_deadline.reset(self._token_on_deadline)
            request_deadline.reset(self._token_deadline)
            request_max_delay.reset(self._token_max_delay)
            request_max_attempts.reset(self._token_max_attempts)

        def loop_exit(self) -> bool:
            """
            Evaluate time left at the end of an updater loop.
            Update status as this is at updater.update completion.

            :return: True to break from updater loop, False if not
            """
            # coverage is percentage of successful updaters
            self.coverage = int(
                round(100 * (self.updaters_successful) / self.updaters_count, 0)
            )
            self.update_result.update({"coverage": self.coverage})

            self.done_at = time.monotonic()
            result = f"done, {self._result}"
            self.previous_done_at = self.done_at
            time_left = self.dead_line - self.done_at
            time_info = f", max_delay {self.max_delay}"

            if not self.continue_update:
                # if not in continue_update mode ignore this
                self.track_updater.update({"log": f"{result}{time_info}"})
                return False

            if self.update_on_deadline:
                time_info = f", time left: {round(time_left, 1)} of {self.max_delay}"
            _LOGGER.debug("Update by %s, %s", self._updater, f"{result}{time_info}")
            self.track_updater.update({"log": f"{result}{time_info}"})

            # force break from loop if on deadline,
            # no time left and not all updaters are done.
            if (
                (self.updaters_started < self.updaters_count)
                and self.update_on_deadline
                and (time_left <= 0)
            ):
                self.dead_lined = "Update deadline reached, " + self._updaters_count_log
                self.update_result.update({"error": self.dead_lined})
                # signal to break from loop
                return True

            return False

        def loop_evaluate(self) -> bool:
            """
            Once all updaters are done evaluate if it was successful.

            :return: TRue if success, False if all failed
            """
            self.success = (
                self.updaters_started > 0
                and self.updaters_successful == self.updaters_count
            )
            self.partial = (
                not self.success
                and self.updaters_successful > 0
                and self.continue_update
            )
            self.all_timed_out = (
                self.updaters_count > 0
                and self.updaters_timed_out == self.updaters_started
            )

            # backward compatible, no updaters was never raised and updated data
            # warn and add as failed result, but do not raise
            if not self.updaters_count:
                self.update_result.update({"error": "No updaters registered"})
                self.abort()
                _LOGGER.warning("No updaters registered")

            # if all updaters timed out signal to raise EnvoyCommunicationError
            if self.all_timed_out:
                _msg = (
                    # use dead_lined message if it happened and loop was exited early
                    self.dead_lined
                    if bool(self.dead_lined)
                    else (
                        f"Timeout for all tried updaters ({self.updaters_timed_out} of {self.updaters_count})"
                    )
                )
                self.update_result.update({"error": _msg})
                return False
            return True

        def end(self) -> bool:
            """
            End of update run, check for partial data to signal. This is
            after _validate_update.

            :return: true if all ok, false if not success and partial data
            """
            self.update_result.update(
                {"success": self.success, "partial": self.partial}
            )
            return not (not self.success and self.partial)

        @property
        def _updaters_count_log(self) -> str:
            return (
                f"updater count: {self.updaters_count}, "
                + f"started: {self.updaters_started} of which "
                + f"success: {self.updaters_successful}, "
                + f"time-outs: {self.updaters_timed_out}"
            )

        @property
        def _result(self) -> str:
            return (
                "took: "
                + f"{round(self.done_at - self.previous_done_at, 1)}/"
                + f"{round(self.done_at - self.update_start, 1)}, "
                + f"result: {self.coverage}, "
                + self._updaters_count_log
            )

        @property
        def err_msg(self) -> str:
            return self.update_result.get("error", "")

        def err(
            self, message: str | None = None, err: BaseException | None = None
        ) -> None:
            print(f"*** err {message} {err!s}")
            self.update_result.update(
                {
                    "error": (
                        f"{message or ''}"
                        + ("" if err is None else f" {type(err).__name__} {err!s}")
                    )
                    .replace("  ", " ")
                    .strip(),
                }
            )

        def abort(self) -> None:
            print("*** abort.")
            self._failure_history.append(self.update_result)

    @property
    def last_update_result(self) -> dict[str, Any]:
        """
        Return status of last :py:meth:`~pyenphase.Envoy.update` call.
        If update() raised on a call, use the raised error as primary
        result indicator.

        Returns a dict with status and proceedings of the last update
        call. Keys are:

        - success : bool True if no issues
        - partial : bool True if partial data was collected
        - started : start time of update
        - continue_update : bool, True if continue_update was enabled
        - coverage : int, percentage of updaters that was successful
        - error : error description, only present if error occurred
        - updaters : dict with status description of each update keyed by updater name
        - settings : dict with retry settings as reported by :py:meth:`~pyenphase.Envoy.set_retry_policy`

        Success indicates if all updaters had success. When success is
        False, partial True indicates at least 1 updater retrieved data and
        no other error occurred. Missing data is reported as `None` or `{}`
        in :py:class:`~pyenphase.EnvoyData`.

        Coverage reports percentage of updaters that where successful. Any value
        below 100 signals that not all data was retrieved.

        Updaters is a dict with a descriptive result keyed by each updater called,
        see below example. It is also logged in debug mode. Each entry is a dict:

        - log: a descriptive log line that may contain following parts:
            - 2 of 4:  number of processed updaters and total count of updaters
            - done after 0.5/1.0: time the update took and total time used
            - time left: 149.0 of 150: time left of overall time budget
            - timeouts 0: number of timeout and deadlines that occurred
            - result: 50: coverage (see above) after this updater completed
            - not-started: updater was not processed, no further details
        - error: error description, only present if error occurred for the updater
        - status: result of processing:
            - done: made it to the end without issues
            - timeout: had timeout
            - deadline: request on deadline passed it already at start
            - error: had an error
            - not-started: was never executed because of prior timeout or deadline

        :return: dict
        """
        return deepcopy(self._utrack.update_result)

    @property
    def diagnostics(self) -> dict[str, Any]:
        """
        Returns diagnostic information on pyenphase operation.

        Diagnostic information is returned in a dict keyed by
        diagnostic topic:

        - :update_history: result of last 60 :py:meth:`~pyenphase.Envoy.update` calls as
            described in :py:meth:`~pyenphase.Envoy.last_update_result`.

        - :update_failure_history: result of last 120 failed :py:meth:`~pyenphase.Envoy.update` calls as
            described in :py:meth:`~pyenphase.Envoy.last_update_result`.

        :return: dict with various diagnostics data
        """
        return {
            "update_history": self._utrack.update_history,
            "update_failure_history": self._utrack.failure_history,
        }

    def merge_data(self, merge_data: EnvoyData) -> EnvoyData:
        """
        Update Envoy.data from merge_data members values.

        Each merge_data member that is not None or {} will update the same member
        in Envoy.data.

        :Note: Be aware when merging partial data as part of :py:class:`~pyenphase.EnvoyPartialUpdate`
            exception handling, you are working with missing data that is still still None or {}. Or with
            data purposely set to None or {} to signal specific situations. See
             :any:`update_retry_policies_doc` documentation for details.

        :param merge_data: EnvoyData record from which fields that contain data
            are stored in Envoy.data. Fields that are None or {} are skipped
            and not updated in Envoy.data.
        :raises ValueError: if Envoy.data is not yet initialized by update call.
        :return: updated Envoy.data record.

        """
        if not (self.data):
            raise ValueError("Tried to merge data before Envoy was queried.")
        slots = getattr(type(merge_data), "__slots__", ())
        items = (
            (name, getattr(merge_data, name))
            for name in slots
            if hasattr(merge_data, name)
        )
        for name, value in items:
            if name == "raw":
                self.data.raw.update(merge_data.raw)
            elif value is not None and value != {}:
                setattr(self.data, name, value)
        return self.data

    async def _json_request(
        self, end_point: str, data: dict[str, Any] | None, method: str | None = None
    ) -> Any:
        """
        Make a request to the Envoy and return the JSON response.

        Uses _request() to obtain response and returns response content
        as formatted JSON.

        :param endpoint: Envoy Endpoint to access, start with leading /
        :param data: data dictionary to send to the Envoy, defaults to None
        :param method: method to use to send data dictionary,
            POST if none, only used for data send
        :raises EnvoyCommunicationError: when aiohttp Client, Timeout or
            JSONDecodeError error occurs.
        :raises EnvoyHTTPStatusError: when HTTP status is not 2xx
        :raises EnvoyClientClosedError: when aiohttp client is closed
        :return: response content as JSON
        """
        progress = "request"
        try:
            # note: _request will test client closed and raise EnvoyClientClosedError
            response = await self._request(end_point, data, method)
            async with response:  # release response on error
                if not (200 <= response.status < 300):
                    # body and status already logged by _request when debug is enabled
                    raise EnvoyHTTPStatusError(response.status, str(response.url))

                progress = "response.read"
                return json_loads(end_point, await response.read())
        except aiohttp.ClientError as err:
            _LOGGER.debug(
                "Request to %s failed in %s stage with ClientError: %s",
                end_point,
                progress,
                err,
            )
            raise EnvoyCommunicationError(
                f"aiohttp ClientError ({progress}) {err!s}"
            ) from err
        except TimeoutError as err:
            _LOGGER.debug(
                "Request to %s timed out in %s stage: %s", end_point, progress, err
            )
            raise EnvoyCommunicationError(f"Timeout ({progress}) {err!s}") from err
        except orjson.JSONDecodeError as err:
            _LOGGER.debug("Request to %s returns invalid JSON: %s", end_point, err)
            raise EnvoyCommunicationError(
                f"Invalid JSON response from {end_point}: {err}"
            ) from err

    async def go_on_grid(self) -> dict[str, Any]:
        """
        Make a request to the Envoy to go on grid.

        POST {"mains_admin_state": "closed"} to /ivp/ensemble/relay directing
        to connect to the grid. Requires ENPOWER installed.

        :raises EnvoyFeatureNotAvailable: If ENPOWER feature is not available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON returned by Envoy
        """
        if not self.supported_features & SupportedFeatures.ENPOWER:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        return await self._json_request(URL_GRID_RELAY, {"mains_admin_state": "closed"})

    async def go_off_grid(self) -> dict[str, Any]:
        """
        Make a request to the Envoy to go off grid.

        POST {"mains_admin_state": "open"} to /ivp/ensemble/relay directing
        to disconnect from the grid. Requires ENPOWER installed.

        :raises EnvoyFeatureNotAvailable: If ENPOWER feature is not available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON returned by Envoy
        """
        if not self.supported_features & SupportedFeatures.ENPOWER:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        return await self._json_request(URL_GRID_RELAY, {"mains_admin_state": "open"})

    async def update_dry_contact(self, new_data: dict[str, Any]) -> dict[str, Any]:
        """
        Update settings for an Enpower dry contact relay.

        POST updated dry contact settings to /ivp/ss/dry_contact_settings
        in the Envoy. New_data dict can contain one or more of below items
        to set. The key/value for "id" is required to identify the relay.
        Only include key/values to change.

        .. code-block:: json

            {
                "id": "<relay-id>",
                "grid_action": "value",
                "micro_grid_action": "value",
                "gen_action": "value",
                "override": "value",
                "load_name": "value",
                "mode": "value",
                "soc_low": "value",
                "soc_high": "value",
            },

        Settings specified in the data dict are updated in the
        internally stored dry_contact_settings and send as a whole
        to update the Envoy.

        :param new_data: dict of settings to change, "id" key/value required
        :raises EnvoyFeatureNotAvailable: If ENPOWER feature is not available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :raises ValueError: If no "id" key is present in data dict to send.
        :return: dry_contact_settings JSON returned by Envoy
        """
        # All settings for the relay must be sent in the POST or it may crash the Envoy

        if not self.supported_features & SupportedFeatures.ENPOWER:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )

        if not (id_ := new_data.get("id")):
            raise ValueError("You must specify the dry contact ID in the data object.")
        # Get the current settings for the relay from EnvoyData and merge with the new settings
        if not (current_data := self.data):
            raise ValueError(
                "Tried to set dry contact settings before the Envoy was queried."
            )
        current_model = current_data.dry_contact_settings[id_]
        new_model = replace(current_model, **new_data)

        return await self._json_request(
            URL_DRY_CONTACT_SETTINGS, {"dry_contacts": new_model.to_api()}
        )

    async def open_dry_contact(self, id: str) -> dict[str, Any]:
        """
        Open a dry contact relay.

        POST {"dry_contacts": {"id": id, "status": "open"}} to Envoy to
        open dry contact with specified id. Upon successful POST,
        update dry contact status in internal data as Envoy needs some time
        to implement the change and have status updated.

        :param id: relay id of dry contact relay to open
        :raises EnvoyFeatureNotAvailable: If ENPOWER feature is not available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON response of Envoy
        """
        if not self.supported_features & SupportedFeatures.ENPOWER:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )

        result = await self._json_request(
            URL_DRY_CONTACT_STATUS, {"dry_contacts": {"id": id, "status": "open"}}
        )
        # The Envoy takes a few seconds before it will reflect the new state of the relay
        # so we preemptively update it
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
        self.data.dry_contact_status[id].status = DryContactStatus.OPEN
        return result

    async def close_dry_contact(self, id: str) -> dict[str, Any]:
        """
        Close a dry contact relay.

        POST {"dry_contacts": {"id": id, "status": "closed"}} to Envoy to
        close dry contact with specified id. Upon successful POST,
        update dry contact status in internal data as Envoy needs some time
        to implement the change and have status updated.

        :param id: relay id of dry contact relay to open
        :raises EnvoyFeatureNotAvailable: If ENPOWER feature is not available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON response of Envoy
        """
        if not self.supported_features & SupportedFeatures.ENPOWER:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )

        result = await self._json_request(
            URL_DRY_CONTACT_STATUS, {"dry_contacts": {"id": id, "status": "closed"}}
        )
        # The Envoy takes a few seconds before it will reflect the new state of the relay
        # so we preemptively update it
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
        self.data.dry_contact_status[id].status = DryContactStatus.CLOSED
        return result

    async def set_generator_mode(self, mode: str) -> dict[str, Any]:
        """
        Set the standby generator operation mode.

        POST {"gen_cmd": mode} to /ivp/ss/gen_mode to set the generator
        mode. Accepted modes are "off", "on" and "auto"; input is
        normalized to lowercase before sending, matching the casing the
        endpoint reports on live firmware (D8.3.5169 reports e.g.
        ``{"gen_cmd": "on"}``). Requires a system with an Enpower and
        standby generator installed. Upon successful POST, update the
        generator mode in internal data as the Envoy needs some time to
        implement the change and have status updated.

        :param mode: generator mode to set, one of "off", "on" or "auto"
        :raises EnvoyFeatureNotAvailable: If GENERATOR feature is not available in Envoy
        :raises ValueError: If mode is not one of "off", "on" or "auto"
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON returned by Envoy
        """
        if not self.supported_features & SupportedFeatures.GENERATOR:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        gen_cmd = mode.lower()
        if gen_cmd not in GENERATOR_MODES:
            raise ValueError(
                f"Invalid generator mode: {mode}. "
                f"Valid modes: {', '.join(sorted(GENERATOR_MODES))}"
            )
        result = await self._json_request(URL_GEN_MODE, {"gen_cmd": gen_cmd})
        # The Envoy takes a few seconds before it will reflect the new mode
        # so we preemptively update it
        if self.data and self.data.generator_mode:
            self.data.generator_mode.gen_cmd = gen_cmd
        return result

    async def update_generator_schedule(
        self, new_data: dict[str, Any], refresh: bool = False
    ) -> dict[str, Any]:
        """
        Update the standby generator schedule settings.

        POST updated generator schedule settings to /ivp/ss/gen_schedule
        in the Envoy. New_data dict can contain one or more of below
        items to set. Only include key/values to change.

        .. code-block:: json

            {
                "exercise_freq_in_weeks": 1,
                "exercise_day": "Mon",
                "exercise_start": 840,
                "exercise_duration": 20,
                "default_start_soc": 30,
                "default_stop_soc": 70,
            },

        Settings specified in the data dict are updated in the
        internally stored generator_schedule and send as a whole to
        update the Envoy, as partial updates are not supported by the
        endpoint. The exercise_day value is case insensitive and
        normalized to the capitalized short day name the firmware
        reports, e.g. "Thu".

        Value domains match the official Enphase app: exercise_day
        "Mon" through "Sun", exercise_start 0-1439 minutes after
        midnight, exercise_duration 10-60 minutes in steps of 10,
        exercise_freq_in_weeks 1-4 and the SOC values 0-100. Firmware
        accepts and persists out-of-domain durations, but the Enlighten
        UI can not display them, so the vendor domain is enforced.

        The default_start_soc and default_stop_soc are applied by the
        firmware as the active generator start/stop SOC, as reported in
        /ivp/ensemble/generator. They are part of the schedule document
        and are always sent, so an update also (re)applies the SOC
        values held in :any:`EnvoyData.generator_schedule` at the time
        of the call. On systems with Enphase batteries this matters
        when the Enphase app or cloud changed them since the last data
        collection, as the update would set them back to the values in
        the stored data. Handle this in one of three ways: specify
        refresh to re-read the schedule from the Envoy right before the
        settings are merged into it, use :any:`Envoy.update` before the
        call, or include the wanted SOC values in the settings to
        change.

        The Envoy returns the resulting generator schedule, which is
        used to update :any:`EnvoyData.generator_schedule` and the raw
        data. Callers can use the returned data or the updated model to
        verify the applied settings. If the Envoy does not return a
        complete schedule document, the stored data is left at the last
        known state rather than at an optimistic one and
        EnvoyCommunicationError is raised. The update was sent in that
        case, use :any:`Envoy.update` to establish the actual state.

        Be aware that when the Envoy returns an incomplete document as a
        refresh reply, the stored data for the generator_schedule is set
        to None and an EnvoyCommunicationError is raised.

        :param new_data: dict of settings to change
        :param refresh: re-read the schedule from the Envoy before
            merging the settings to change into it
        :raises EnvoyFeatureNotAvailable: If GENERATOR or GENERATOR_SCHEDULE
            feature is not available in Envoy
        :raises EnvoyFeatureNotAvailable: If this firmware does not expose the gen_schedule endpoint
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :raises ValueError: If an unknown setting is specified or a value is out of range
        :raises ValueError: If the resulting default_start_soc is not lower than default_stop_soc
        :raises EnvoyCommunicationError: If the Envoy does not return a complete schedule document
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: generator schedule JSON returned by Envoy
        """
        if (
            not self.supported_features & SupportedFeatures.GENERATOR
            or not self.supported_features & SupportedFeatures.GENERATOR_SCHEDULE
        ):
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        if not (data := self.data):
            raise ValueError(
                "Tried to set generator schedule before the Envoy was queried."
            )
        if refresh:
            # re-read before merging so settings changed by the Enphase
            # cloud or app since the last data collection are not echoed
            # back with stale values
            # If we are here then probe detected a valid generator schedule.
            # _model_from_document by default raises EnvoyCommunicationError
            # on 3 error types including KeyError.
            # force generator_schedule data to None on error to avoid reuse
            # of old values that may have been changed by cloud
            current = await self._json_request(URL_GEN_SCHEDULE, None)
            try:
                data.generator_schedule = self._model_from_document(
                    URL_GEN_SCHEDULE,
                    current,
                    EnvoyGeneratorSchedule.from_api,
                    "The Envoy returned an incomplete generator schedule, "
                    "no data was changed and no update was sent",
                )
            except EnvoyCommunicationError:
                # force current schedule data to None to prevent reuse of old data
                data.generator_schedule = None
                raise
            finally:
                data.raw[URL_GEN_SCHEDULE] = current
        if data.generator_schedule is None:
            raise EnvoyFeatureNotAvailable(
                "The generator schedule endpoint is incomplete, "
                "has issues or is no longer available on this Envoy."
            )
        new_data = self._validated_generator_schedule(new_data, data.generator_schedule)
        # merge with the current settings and send the whole document
        new_model = replace(data.generator_schedule, **new_data)
        result = await self._json_request(URL_GEN_SCHEDULE, new_model.to_api())
        # The Envoy returns the resulting schedule, use it to keep the
        # raw and the typed data consistent until the next data update.
        # Build the model first: if the reply is not a complete document
        # the stored data is left at the last known state rather than at
        # an optimistic one the Envoy never confirmed.
        message = (
            "The Envoy returned an incomplete generator schedule for the update, "
            "the update was sent but the stored data was left unchanged"
        )
        # _model_from_document will raise EnvoyCommunicationError on None
        new_state = self._model_from_document(
            URL_GEN_SCHEDULE,
            result,
            EnvoyGeneratorSchedule.from_api,
            message,
        )

        data.raw[URL_GEN_SCHEDULE] = result
        data.generator_schedule = new_state
        return result

    def _model_from_document(
        self,
        end_point: str,
        document: Any,
        from_api: Callable[[Any], _ModelT],
        message: str,
    ) -> _ModelT:
        """
        Build a data model from a document returned by the Envoy.

        Used to verify a document returned before a write action
        is executed and data is send by the write or after a write
        action is completed before any stored data is replaced
        with it.

        :param end_point: Envoy endpoint the document came from
        :param document: JSON document returned by the Envoy
        :param from_api: model method to build the model from the document
        :param message: message to report if the document is incomplete
        :raises EnvoyCommunicationError: If the document is not a complete
            document and KeyError, TypeError or IndexError are raised by from_api.
        :return: data model built from the document
        """
        try:
            return from_api(document)
        except (KeyError, TypeError, IndexError) as err:
            # from_api returned data format errors
            _LOGGER.debug(
                "Incomplete document returned by %s: %s %s", end_point, err, document
            )
            raise EnvoyCommunicationError(f"{message}: {end_point} {err!s}") from err

    def _validated_generator_schedule(
        self, new_data: dict[str, Any], current: EnvoyGeneratorSchedule
    ) -> dict[str, Any]:
        """
        Validate generator schedule settings to change.

        Only settings present in the data dict are validated, values
        are returned normalized where applicable.

        :param new_data: dict of settings to change
        :param current: current generator schedule to validate the
            settings to change against
        :raises ValueError: If an unknown setting is specified or a value is out of range
        :raises ValueError: If the resulting default_start_soc is not lower than default_stop_soc
        :return: validated and normalized settings to change
        """
        if unknown := set(new_data) - GENERATOR_SCHEDULE_SETTINGS:
            raise ValueError(
                f"Unknown generator schedule setting(s): {', '.join(sorted(unknown))}. "
                f"Valid settings: {', '.join(sorted(GENERATOR_SCHEDULE_SETTINGS))}"
            )
        validated = dict(new_data)
        if (freq := validated.get("exercise_freq_in_weeks")) is not None and (
            not 1 <= freq <= 4
        ):
            raise ValueError("exercise_freq_in_weeks must be between 1 and 4 weeks")
        if (day := validated.get("exercise_day")) is not None:
            exercise_day = str(day).capitalize()
            if exercise_day not in GENERATOR_EXERCISE_DAYS:
                raise ValueError(
                    f"Invalid exercise day: {day}. "
                    f"Valid days: {', '.join(GENERATOR_EXERCISE_DAYS)}"
                )
            validated["exercise_day"] = exercise_day
        if (start := validated.get("exercise_start")) is not None and (
            not 0 <= start <= 1439
        ):
            raise ValueError(
                "exercise_start must be between 0 and 1439 minutes after midnight"
            )
        if (duration := validated.get("exercise_duration")) is not None and (
            not 10 <= duration <= 60 or duration % 10 != 0
        ):
            raise ValueError(
                "exercise_duration must be between 10 and 60 minutes in steps of 10"
            )
        for soc_key in ("default_start_soc", "default_stop_soc"):
            if (soc := validated.get(soc_key)) is not None and not 0 <= soc <= 100:
                raise ValueError(f"{soc_key} must be between 0 and 100")
        # the generator starts at the low SOC and stops at the high one,
        # verify the resulting pair against the settings not being changed
        start_soc = validated.get("default_start_soc", current.default_start_soc)
        stop_soc = validated.get("default_stop_soc", current.default_stop_soc)
        if start_soc >= stop_soc:
            raise ValueError(
                f"default_start_soc ({start_soc}) must be lower than "
                f"default_stop_soc ({stop_soc})"
            )
        return validated

    async def set_generator_charge_from_generator(
        self, charge_from_generator: bool, refresh: bool = False
    ) -> dict[str, Any]:
        """
        Enable or disable battery charging from the standby generator.

        POST the generator configuration with only charge_from_generator
        changed to /ivp/ss/gen_config. The configuration is sent as a
        whole, built from :any:`EnvoyData.generator_config`, as partial
        updates are not supported by the endpoint. Other gen_config
        fields (name plate rating, max continuous amps, generator
        type/model/manufacturer, start method) are installer-grade
        settings and are intentionally not settable through this
        library.

        The Envoy returns the resulting generator configuration, which
        is used to update :any:`EnvoyData.generator_config` and the raw
        data. Callers can use the returned data or the updated model to
        verify the applied setting. This matters here: on systems
        without Enphase batteries the Envoy accepts the request with
        HTTP 200 but normalizes charge_from_generator back to true,
        verified live on firmware D8.3.5169. If the Envoy does not
        return a complete configuration document, the stored data is
        left at the last known state rather than at an optimistic one
        and EnvoyCommunicationError is raised. The update was sent in
        that case, use :any:`Envoy.update` to establish the actual
        state.

        The configuration is sent as a whole, so the values held in
        :any:`EnvoyData.generator_config` at the time of the call are
        sent along with the changed setting. If the Enphase app or
        cloud changed the configuration since the last data collection,
        the update would set it back to the values in the stored data.
        Handle this by specifying refresh to re-read the configuration
        from the Envoy right before the setting is changed in it, or by
        using :any:`Envoy.update` before the call.


        Be aware that when the Envoy returns an incomplete document as a
        refresh reply, the stored data for the generator_config is set
        to None and an EnvoyCommunicationError is raised.

        :param charge_from_generator: True to allow charging batteries
            from the generator, False to disallow
        :param refresh: re-read the configuration from the Envoy before
            changing the setting in it
        :raises EnvoyFeatureNotAvailable: If GENERATOR feature is not available in Envoy
        :raises TypeError: If charge_from_generator is not of type bool
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :raises EnvoyCommunicationError: If the Envoy does not return a complete configuration document
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: generator configuration JSON returned by Envoy
        """
        if not self.supported_features & SupportedFeatures.GENERATOR:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        if type(charge_from_generator) is not bool:
            raise TypeError("charge_from_generator must be of type bool")
        if not (data := self.data):
            raise ValueError(
                "Tried to set charge from generator before the Envoy was queried."
            )
        if refresh:
            # re-read before merging so configuration changed by the
            # Enphase cloud or app since the last data collection is not
            # echoed back with stale values
            current = await self._json_request(URL_GEN_CONFIG, None)
            try:
                data.generator_config = self._model_from_document(
                    URL_GEN_CONFIG,
                    current,
                    EnvoyGeneratorConfig.from_api,
                    "The Envoy returned an incomplete generator configuration, "
                    "no data was changed and no update was sent",
                )
            except EnvoyCommunicationError:
                # force current configuration data to None to prevent reuse of old data
                data.generator_config = None
                raise
            finally:
                data.raw[URL_GEN_CONFIG] = current

        # gen_config is the GENERATOR detection gate, so it is always
        # collected during update when the feature is available
        # catch if it changes on the fly
        if data.generator_config is None:
            raise EnvoyFeatureNotAvailable(
                "The generator configuration endpoint is incomplete, "
                "has issues or is no longer available on this Envoy."
            )
        new_model = replace(
            data.generator_config, charge_from_generator=charge_from_generator
        )
        result = await self._json_request(URL_GEN_CONFIG, new_model.to_api())
        # The Envoy returns the resulting configuration, use it to keep
        # the raw and the typed data consistent until the next update.
        # Build the model first: if the reply is not a complete document
        # the stored data is left at the last known state rather than at
        # an optimistic one the Envoy never confirmed.
        new_state = self._model_from_document(
            URL_GEN_CONFIG,
            result,
            EnvoyGeneratorConfig.from_api,
            "The Envoy returned an incomplete generator configuration for the update, "
            "the update was sent but the stored data was left unchanged",
        )
        data.raw[URL_GEN_CONFIG] = result
        data.generator_config = new_state
        return result

    async def set_acb_sleep(self, configs: list[dict[str, Any]]) -> dict[str, Any]:
        """
        Configure sleep mode for one or more ACB (AC Battery) devices.

        PUT {"acb_sleep": [{"serial_num": "...", "sleep_min_soc": x, "sleep_max_soc": y}, ...]}
        to Envoy to set sleep thresholds per device.

        :param configs: List of dicts, each with keys serial_num (str),
            sleep_min_soc (int 0-100), sleep_max_soc (int 0-100).
        :raises EnvoyFeatureNotAvailable: If ACB feature is not available in Envoy
        :raises ValueError: If configs is empty or any entry has invalid/missing fields.
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON response of Envoy
        """
        if not self.supported_features & SupportedFeatures.ACB:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        if not configs:
            raise ValueError("configs must not be empty.")
        acb_sleep = []
        serial_nums: list[str] = []
        for i, cfg in enumerate(configs):
            if "serial_num" not in cfg:
                raise ValueError(f"configs[{i}] missing required key 'serial_num'.")
            if "sleep_min_soc" not in cfg:
                raise ValueError(f"configs[{i}] missing required key 'sleep_min_soc'.")
            if "sleep_max_soc" not in cfg:
                raise ValueError(f"configs[{i}] missing required key 'sleep_max_soc'.")
            serial_num = str(cfg["serial_num"]).strip()
            if not serial_num:
                raise ValueError(f"configs[{i}] serial_num must not be empty.")
            min_soc = cfg["sleep_min_soc"]
            max_soc = cfg["sleep_max_soc"]
            # Coerce to integers and validate
            try:
                min_soc = int(min_soc)
                max_soc = int(max_soc)
            except (TypeError, ValueError) as err:
                raise ValueError(
                    f"configs[{i}] sleep_min_soc and sleep_max_soc must be numeric integers."
                ) from err
            if not (0 <= min_soc <= 100):
                raise ValueError(
                    f"configs[{i}] sleep_min_soc {min_soc} is out of range 0-100."
                )
            if not (0 <= max_soc <= 100):
                raise ValueError(
                    f"configs[{i}] sleep_max_soc {max_soc} is out of range 0-100."
                )
            # Validate that min_soc <= max_soc
            if min_soc > max_soc:
                raise ValueError(
                    f"configs[{i}] sleep_min_soc {min_soc} must be <= sleep_max_soc {max_soc}"
                )
            serial_nums.append(serial_num)
            acb_sleep.append(
                {
                    "serial_num": serial_num,
                    "sleep_min_soc": min_soc,
                    "sleep_max_soc": max_soc,
                }
            )
        await self._validate_acb_serials_or_raise(serial_nums)
        try:
            return await self._json_request(
                URL_ACB_CONFIG, {"acb_sleep": acb_sleep}, method="PUT"
            )
        except EnvoyHTTPStatusError as err:
            if err.status_code == HTTPStatus.BAD_REQUEST:
                raise ValueError(
                    "Envoy rejected ACB sleep request (HTTP 400). Check serial numbers and SOC values."
                ) from err
            raise

    async def clear_acb_sleep(self, serial_nums: list[str]) -> dict[str, Any]:
        """
        Clear sleep mode for one or more ACB (AC Battery) devices.

        DELETE {"acb_sleep": [{"serial_num": "..."}, ...]}
        to Envoy to cancel sleep or wake specified devices.

        :param serial_nums: List of ACB device serial numbers.
        :raises EnvoyFeatureNotAvailable: If ACB feature is not available in Envoy
        :raises ValueError: If serial_nums is empty or contains empty serials.
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :return: JSON response of Envoy
        """
        if not self.supported_features & SupportedFeatures.ACB:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        if not serial_nums:
            raise ValueError("serial_nums must not be empty.")

        acb_sleep = []
        normalized_serials: list[str] = []
        for i, serial_num in enumerate(serial_nums):
            serial_num_str = str(serial_num).strip()
            if not serial_num_str:
                raise ValueError(f"serial_nums[{i}] must not be empty.")
            normalized_serials.append(serial_num_str)
            acb_sleep.append({"serial_num": serial_num_str})

        await self._validate_acb_serials_or_raise(normalized_serials)

        try:
            return await self._json_request(
                URL_ACB_CONFIG, {"acb_sleep": acb_sleep}, method="DELETE"
            )
        except EnvoyHTTPStatusError as err:
            if err.status_code == HTTPStatus.BAD_REQUEST:
                raise ValueError(
                    "Envoy rejected ACB sleep clear request (HTTP 400). Check serial numbers."
                ) from err
            raise

    async def _known_acb_serials(self) -> set[str]:
        """Return known ACB serials from loaded data."""
        if self.data is None:
            raise EnvoyError("Envoy data not initialized. Call update() first.")
        if not self.data.acb_inventory:
            return set()
        return set(self.data.acb_inventory)

    async def _validate_acb_serials_or_raise(self, serial_nums: list[str]) -> None:
        """Validate requested serials against known ACB devices when available."""
        known_serials = await self._known_acb_serials()
        if not known_serials:
            return

        invalid_serials = sorted(
            {serial for serial in serial_nums if serial not in known_serials}
        )
        if invalid_serials:
            known_sorted = ", ".join(sorted(known_serials))
            invalid_sorted = ", ".join(invalid_serials)
            raise ValueError(
                f"Unknown ACB serial number(s): {invalid_sorted}. Known ACB serials: {known_sorted}."
            )

    async def enable_charge_from_grid(self) -> dict[str, Any]:
        """
        Enable charge from grid for Encharge batteries.

        Set charge_from_grid true in internal stored
        tariff data and send updated tariff data to Envoy using PUT.
        This will update the charge from grid setting to true
        in the Envoy.

        :raises EnvoyFeatureNotAvailable: If no Encharge or IQ batteries are available
        :raises EnvoyFeatureNotAvailable: If no TARIFF data is available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :return: JSON response of Envoy
        """
        self._verify_tariff_storage_or_raise()
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
            assert self.data.tariff is not None  # nosec
            assert self.data.tariff.storage_settings is not None  # nosec
        self.data.tariff.storage_settings.charge_from_grid = True
        return await self._json_request(
            URL_TARIFF, {"tariff": self.data.tariff.to_api()}, method="PUT"
        )

    async def disable_charge_from_grid(self) -> dict[str, Any]:
        """
        Disable charge from grid for Encharge batteries.

        Set charge_from_grid false in internal stored
        tariff data and send updated tariff data to Envoy using PUT.
        This will update the charge from grid setting to false
        in the Envoy.

        :raises EnvoyFeatureNotAvailable: If no Encharge or IQ batteries are available
        :raises EnvoyFeatureNotAvailable: If no TARIFF data is available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :return: JSON response of Envoy
        """
        self._verify_tariff_storage_or_raise()
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
            assert self.data.tariff is not None  # nosec
            assert self.data.tariff.storage_settings is not None  # nosec
        self.data.tariff.storage_settings.charge_from_grid = False
        return await self._json_request(
            URL_TARIFF, {"tariff": self.data.tariff.to_api()}, method="PUT"
        )

    async def set_storage_mode(
        self,
        mode: EnvoyStorageMode,
        disable_optimized_schedules: bool = False,
    ) -> dict[str, Any]:
        """
        Set the Encharge storage mode.

        Set storage_mode in internal stored tariff data to specified
        mode and send updated tariff data to /admin/lib/tariff in Envoy
        using PUT. This will update the storage mode setting
        in the Envoy.

        On firmware where optimized schedules are supported, set
        ``disable_optimized_schedules=True`` to also set ``opt_schedules``
        to ``False`` alongside the mode change. When ``opt_schedules`` is
        ``True``, writes to ``storage_settings.mode`` are accepted by the
        gateway and return HTTP 200, but are silently ignored by the battery
        controller. See :ref:`battery-mode-overwritten` for details on cloud reconciliation
        behaviour.

        :param mode: storage mode to set
        :param disable_optimized_schedules: set ``opt_schedules`` to ``False``
            alongside the mode change
        :raises EnvoyFeatureNotAvailable: If no Encharge or IQ batteries are available
        :raises EnvoyFeatureNotAvailable: If no TARIFF data is available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :return: JSON response of Envoy
        """
        self._verify_tariff_storage_or_raise()
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
            assert self.data.tariff is not None  # nosec
            assert self.data.tariff.storage_settings is not None  # nosec
        if type(mode) is not EnvoyStorageMode:
            raise TypeError("Mode must be of type EnvoyStorageMode")
        self.data.tariff.storage_settings.mode = mode
        if (
            disable_optimized_schedules
            and self.data.tariff.storage_settings.opt_schedules is not None
        ):
            self.data.tariff.storage_settings.opt_schedules = False
        return await self._json_request(
            URL_TARIFF, {"tariff": self.data.tariff.to_api()}, method="PUT"
        )

    async def set_reserve_soc(self, value: int) -> dict[str, Any]:
        """
        Set the Encharge reserve state of charge.

        Set reserved_soc in internal stored tariff data to specified
        value and send updated tariff data to /admin/lib/tariff in Envoy
        using PUT. This will update the reserve soc setting
        in the Envoy.

        :param value: reserve soc to set
        :raises EnvoyFeatureNotAvailable: If no Encharge or IQ batteries are available
        :raises EnvoyFeatureNotAvailable: If no TARIFF data is available in Envoy
        :raises errors returned by _json_request: see :py:meth:`pyenphase.Envoy._json_request`
        :raises ValueError: If update was attempted before first data was requested from Envoy
        :return: JSON response of Envoy
        """
        self._verify_tariff_storage_or_raise()
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
            assert self.data.tariff is not None  # nosec
            assert self.data.tariff.storage_settings is not None  # nosec
        self.data.tariff.storage_settings.reserved_soc = round(float(value), 1)
        return await self._json_request(
            URL_TARIFF, {"tariff": self.data.tariff.to_api()}, method="PUT"
        )

    def _verify_tariff_storage_or_raise(self) -> None:
        """
        Verify Encharge or IQ batteries and tariff data are available in Envoy

        :raises EnvoyFeatureNotAvailable: If no Encharge or IQ batteries are available
        :raises EnvoyFeatureNotAvailable: If no TARIFF data is available in Envoy
        :raises ValueError: If update was attempted before first data was requested from Envoy
        """
        if not self.supported_features & SupportedFeatures.ENCHARGE:
            raise EnvoyFeatureNotAvailable(
                "This feature requires Enphase Encharge or IQ Batteries."
            )
        if not self.supported_features & SupportedFeatures.TARIFF:
            raise EnvoyFeatureNotAvailable(
                "This feature is not available on this Envoy."
            )
        if not self.data:
            raise ValueError("Tried access envoy data before Envoy was queried.")
        if TYPE_CHECKING:
            assert self.data is not None  # nosec
        if not self.data.tariff:
            raise ValueError(
                "Tried to configure charge from grid before the Envoy was queried."
            )
        if TYPE_CHECKING:
            assert self.data.tariff is not None  # nosec
        if not self.data.tariff.storage_settings:
            raise EnvoyFeatureNotAvailable(
                "This feature requires Enphase Encharge or IQ Batteries."
            )

    async def fixture_collection(
        self,
        additional_endpoints: list[str] | None = None,
        mask_serials: bool = False,
        strict_masking: bool = False,
        skip_standard: bool = False,
    ) -> dict[str, Any]:
        """
        Collect Envoy endpoints data to use for diagnostics information
        or test fixtures.

        Returns a dict containing endpoint data and a request status log
        for successfully collected Envoy endpoints. Failed endpoints with
        non-2xx HTTP responses keep their body, and callers must check `code`
        in the `<endpoint>_log` entry.

        Standard used list of endpoints is :any:`FIXTURE_LIST`, it can be
        appended using the `additional_endpoints` parameter or ignored
        using the `skip_standard` parameter.

        The endpoint data for each successfully collected endpoint contains
        the data received from the Envoy and can be JSON or text.

        For each endpoint a matching `<endpoint>_log` dict entry is created that
        reports the result of the data retrieval. The `<endpoint>_log` entry itself
        is a dict with multiple keys reporting the request status code, error information
        if any error occurred, request time and duration and if serial masking
        was requested, the status of the masking.

        A timeout or Envoy error aborts the data collection and only the partial
        collected data is returned. This is signalled by the presence of the
        `collection_aborted_log` key in the returned dict, its value contains the
        error. Authentication and other client errors errors for an endpoint are
        logged in the `<endpoint>_log` dict key and collection continues.

        Optional and at best effort, masking or anonymization of serial numbers for the Envoy,
        inverters and various devices can be used. In the data these serial numbers can be
        replaced by neutral generic numbers. Depending on Envoy firmware version, original
        serials may still be present with this option enabled. If any errors occur during serial
        masking, the data may still contain original serial numbers. Set `strict_masking` True to
        exclude these error endpoints from the data. When masking is requested, the `<endpoint>_log`
        will contain a `mask_state` entry reporting the result of the masking as
        :py:class:`~pyenphase.const.MASK_STATE`. Masking uses
        :py:meth:`~pyenphase.anonymization.anonymize_serials`.

        For each successfully collected endpoint returns 2 dict entries, failed endpoints
        may only have the `<endpoint>_log` entry present:

        .. code-block::

            {
                "endpoint": {request_reply_data},
                "<endpoint>_log" :
                    {
                        "code": int,
                        "error": str,
                        "report_time": str,
                        "duration_seconds": float,
                        "mask_state": MASK_STATE
                    }
            }

        The error key in the `<endpoint>_log` entry is only present when
        an error occurs during data collection. In that case `code` will be
        set to 0. The mask_state key is only present if serial masking was
        requested.

        :param additional_endpoints: List of additional endpoints
            to append to the standard list.
        :param mask_serials: if True replaces serials with
            neutral values, default False.
        :param strict_masking: If True remove endpoints with failed masking
            from data, default False.
        :param skip_standard: If True do not use the standard list, default False
        :raises EnvoyAuthenticationRequired: if no prior authentication with the Envoy
            was done, see :py:meth:`Envoy.authenticate`.
        :returns: dict with endpoint data and request status entries for
            successfully collected endpoints. With both `mask_serials` and
            `strict_masking` enabled, endpoints that failed the masking only
            have status entries.
        """
        if self.auth is None:
            raise EnvoyAuthenticationRequired(
                "You must authenticate to the Envoy before making requests."
            )
        collection: dict[str, Any] = {}
        endpoint = ""

        def _safe_error_text(err: BaseException) -> str:
            """Build safe error text from error"""
            status = getattr(err, "status", None)
            if isinstance(status, int) and 100 <= status <= 599:
                return f"{type(err).__name__}: {status}"
            status_code = getattr(err, "status_code", 0)
            if isinstance(status_code, int) and status_code > 0:
                return f"{type(err).__name__}: {status_code}"
            return type(err).__name__

        request_start = time.monotonic()
        # remove multiple entries and maintain order
        targets = list(
            dict.fromkeys(
                # make sure we have leading /
                f"/{end_point.lstrip('/')}"
                for end_point in (
                    (FIXTURE_LIST if not skip_standard else [])
                    + (additional_endpoints or [])
                )
            )
        )
        target_count = len(targets)
        try:
            for endpoint in targets:
                request_start = time.monotonic()
                try:
                    response: aiohttp.ClientResponse = await self._request(endpoint)
                    try:
                        async with response:  # release response on error
                            collection[endpoint] = json_loads(
                                endpoint, await response.read()
                            )  # response.json(loads=orjson.loads)
                    except (orjson.JSONDecodeError, aiohttp.ContentTypeError):
                        async with response:  # release response on error
                            response_text = await response.text(errors="replace")
                        collection[endpoint] = response_text.replace("\n", "")
                except TimeoutError:
                    # includes aiohttp ServerTimeoutError subclasses, abort collection
                    raise
                except (aiohttp.ClientError, EnvoyAuthenticationRequired) as err:
                    # try next endpoint if request fails on formats and other none timeout errors
                    # some Envoy endpoints may return 401 or 403 while auth has been successful
                    # and show here with EnvoyAuthenticationRequired, continue the loop.
                    request_end = time.monotonic()
                    collection[f"{endpoint}_log"] = {
                        "error": _safe_error_text(err),
                        "code": 0,
                        "report_time": time.asctime(),
                        "duration_seconds": round(request_end - request_start, 1),
                    }
                    _LOGGER.debug("Error getting %s: %s", endpoint, repr(err))
                    target_count -= 1
                    continue

                request_end = time.monotonic()
                collection[f"{endpoint}_log"] = {
                    "code": response.status,
                    "report_time": time.asctime(),
                    "duration_seconds": round(request_end - request_start, 1),
                }

            if targets and target_count < 1:
                # all failed, signal as aborted
                collection["collection_aborted_log"] = (
                    "Error getting fixture endpoints, all failed."
                )
                _LOGGER.warning("Error getting fixture endpoints, all failed")

        # end the report on timeout, authentication and other envoy errors
        except (TimeoutError, EnvoyError, EnvoyClientClosedError) as err:
            # only return the request log in this case, will be last in result
            request_end = time.monotonic()
            collection[f"{endpoint}_log"] = {
                "error": _safe_error_text(err),
                "code": 0,
                "report_time": time.asctime(),
                "duration_seconds": round(request_end - request_start, 1),
            }
            _LOGGER.warning(
                "Error getting fixture endpoint %s: %s", endpoint, repr(err)
            )
            collection["collection_aborted_log"] = (
                f"Error getting fixture endpoint: {endpoint} {_safe_error_text(err)}"
            )

        if not mask_serials:
            return collection

        anonymized_collection = anonymize_serials(
            collection, self.serial_number, strict=strict_masking
        )
        if ANONYMIZATION_ERROR_KEY in anonymized_collection:
            _LOGGER.warning(
                "Fixture collection anonymization had errors, verify data %s",
                anonymized_collection[ANONYMIZATION_ERROR_KEY],
            )

        return anonymized_collection
