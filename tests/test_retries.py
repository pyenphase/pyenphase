"""Test tenacity retry functioning."""

import itertools
import logging
import re
from asyncio import CancelledError
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from aioresponses import aioresponses
from tenacity import wait_none
from tenacity.stop import stop_after_delay, stop_before_delay

from pyenphase import Envoy, EnvoyData
from pyenphase.const import (
    DEFAULT_MAX_REQUEST_ATTEMPTS,
    DEFAULT_MAX_REQUEST_DELAY,
    MAX_PROBE_REQUEST_ATTEMPTS,
    URL_PRODUCTION_JSON,
    RetryElements,
)
from pyenphase.exceptions import (
    EnvoyAuthenticationRequired,
    EnvoyClientClosedError,
    EnvoyCommunicationError,
    EnvoyDeadlineExceeded,
    EnvoyError,
    EnvoyFirmwareCheckError,
    EnvoyFirmwareFatalCheckError,
    EnvoyHTTPStatusError,
    EnvoyPartialUpdate,
)
from pyenphase.utilities import client_timeout_as_dict

from .common import (
    load_fixture,
    override_mock,
    prep_envoy,
    start_7_firmware_mock,
)


# Helper function to create ClientConnectorError
def _make_client_connector_error(msg="Test error"):
    """Create a ClientConnectorError that can be converted to string."""

    # Create a simple mock object with the minimal attributes needed
    class MockConnKey:
        ssl = True
        host = "127.0.0.1"
        port = 443

    return aiohttp.ClientConnectorError(
        connection_key=MockConnKey(), os_error=OSError(msg)
    )


LOGGER = logging.getLogger(__name__)


@pytest.mark.asyncio
async def test_full_connected_from_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test envoy connected and replying from start"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure that there was 1 attempt only.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    assert envoy.firmware == "7.6.175"
    assert envoy.part_number == "800-00656-r06"

    data = await envoy.update()
    assert data


@pytest.mark.asyncio
async def test_full_disconnected_from_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test envoy disconnect at start, should return EnvoyFirmwareFatalCheckError."""
    start_7_firmware_mock(mock_aioresponse)
    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # Mock both HTTPS and HTTP since firmware code falls back to HTTP
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(
        EnvoyFirmwareFatalCheckError, match="Unable to connect to Envoy"
    ):
        await envoy.setup()

    # Ensure there were MAX_PROBE_REQUEST_ATTEMPTS attempts.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == MAX_PROBE_REQUEST_ATTEMPTS


@pytest.mark.asyncio
async def test_2_timeout_from_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test envoy timeout at start, timeout is not in retry loop."""
    start_7_firmware_mock(mock_aioresponse)
    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # Mock both HTTPS and HTTP since firmware code falls back to HTTP
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=TimeoutError("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info", exception=TimeoutError("Test timeoutexception")
    )

    with pytest.raises(
        EnvoyFirmwareFatalCheckError, match="Timeout connecting to Envoy"
    ):
        await envoy.setup()

    # Ensure there was only 1 attempt
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1


@pytest.mark.asyncio
async def test_httperror_from_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test envoy httperror at start, is not in retry loop."""
    start_7_firmware_mock(mock_aioresponse)
    # Don't call prep_envoy because we want to control the /info response

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # The test expects no retries, which means we need to trigger the code path
    # that doesn't retry. Since _get_info retries all https exceptions on http, we need to
    # make the first https attempt succeeds but return bad data that causes setup() to fail
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        status=500,  # Return HTTP error status
        body="Server Error",
    )

    with pytest.raises(EnvoyFirmwareCheckError, match="500"):
        await envoy.setup()

    # Ensure there was 1 attempt.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1


@pytest.mark.asyncio
async def test_1_timeout_from_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test envoy timeout at start, timeout is not in retry loop but tries http after https."""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # Mock both HTTPS and HTTP since firmware code falls back to HTTP
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=TimeoutError("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info", status=200, body=await load_fixture(version, "info")
    )

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure there was 1 attempt.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    assert envoy.firmware == "7.6.175"
    assert envoy.part_number == "800-00656-r06"

    data = await envoy.update()
    assert data


@pytest.mark.asyncio
async def test_5_not_connected_at_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test 5 connection failures at start and last one works"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    # Don't call prep_envoy because we want to control the /info response

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # Each retry attempt tries HTTPS first, then falls back to HTTP
    # We want 2 full failures (4 requests) then success on the 3rd attempt (request 5-6)
    # Attempt 1: HTTPS fails, HTTP fails
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    # Attempt 2: HTTPS fails, HTTP fails
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    # Attempt 3: HTTPS fails, HTTP succeeds
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info", status=200, body=await load_fixture(version, "info")
    )
    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure that there were retries.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 3

    assert envoy.firmware == "7.6.175"
    assert envoy.part_number == "800-00656-r06"

    # Now set up the other endpoints for the update call
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    data = await envoy.update()
    assert data


@pytest.mark.asyncio
async def test_2_network_errors_at_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test 2 network error failures at start and 3th works"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    # Don't call prep_envoy because we want to control the /info response

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # we need 2 side effects for each try as https and then http is attempted
    mock_aioresponse.get(
        "https://127.0.0.1/info", exception=aiohttp.ClientError("Test timeoutexception")
    )
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    mock_aioresponse.get(
        "https://127.0.0.1/info", status=200, body=await load_fixture(version, "info")
    )

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure that there were retries.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 3

    assert envoy.firmware == "7.6.175"
    assert envoy.part_number == "800-00656-r06"

    # Now set up the other endpoints for the update call
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    data = await envoy.update()
    assert data


@pytest.mark.asyncio
async def test_network_errors_at_start_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test network error failures at start"""
    start_7_firmware_mock(mock_aioresponse)
    # Don't call prep_envoy because we want to control the /info response

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # We need 3 failures, each could try HTTPS then HTTP fallback
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=aiohttp.ClientError("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(
        EnvoyFirmwareCheckError, match="Unable to query firmware version"
    ):
        await envoy.setup()

    # Ensure that there were retries.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == MAX_PROBE_REQUEST_ATTEMPTS


@pytest.mark.asyncio
async def test_noconnection_at_probe_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test 3 network error failures at start"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()
    envoy.probe_request.retry.wait = wait_none()

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure there was 1 attempt.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/admin/lib/tariff",
        exception=aiohttp.ClientError("Test timeoutexception"),
        repeat=True,
    )

    await envoy.probe()

    stats = envoy.probe_request.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == MAX_PROBE_REQUEST_ATTEMPTS


@pytest.mark.asyncio
async def test_noconnection_at_update_with_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test network error failures at update"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()
    envoy.set_retry_policy(wait_multiplier=0)

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure there was 1 attempt.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    await envoy.probe()

    stats = envoy.probe_request.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    # Test timeout exceptions - need to override existing mock
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/api/v1/production",
        exception=TimeoutError("Test timeoutexception"),
        repeat=True,
    )

    # Clear endpoint cache to force retries
    envoy._endpoint_cache.clear()

    with pytest.raises(EnvoyCommunicationError, match="Timeout"):
        await envoy.update()

    # Don't check statistics here - they get reset between update() calls

    # Test connection errors
    envoy._endpoint_cache.clear()
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/api/v1/production",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(EnvoyCommunicationError, match="aiohttp ClientError"):
        await envoy.update()

    # Check statistics immediately after the failed update
    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == DEFAULT_MAX_REQUEST_ATTEMPTS

    # Test general client errors (equivalent to RemoteProtocolError)
    envoy._endpoint_cache.clear()
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/api/v1/production",
        exception=aiohttp.ClientError("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(EnvoyCommunicationError, match="aiohttp ClientError"):
        await envoy.update()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == DEFAULT_MAX_REQUEST_ATTEMPTS

    # Test network errors (using ClientConnectorError as equivalent)
    envoy._endpoint_cache.clear()
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/api/v1/production",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(EnvoyCommunicationError, match="aiohttp ClientError"):
        await envoy.update()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == DEFAULT_MAX_REQUEST_ATTEMPTS

    # other error EnvoyAuthenticationRequired should end cycle
    # First mock will be consumed, then the EnvoyAuthenticationRequired will stop retries
    envoy._endpoint_cache.clear()
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/api/v1/production",
        exception=_make_client_connector_error("Test timeoutexception"),
    )
    # We can't directly mock EnvoyAuthenticationRequired from aioresponses,
    # so we'll use a 401 status to trigger it
    mock_aioresponse.get(
        "https://127.0.0.1/api/v1/production",
        status=401,
        payload={"message": "Test authentication required"},
    )
    mock_aioresponse.get(
        "https://127.0.0.1/api/v1/production",
        exception=_make_client_connector_error("Should not reach this"),
    )

    with pytest.raises(EnvoyAuthenticationRequired):
        await envoy.update()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 2


@pytest.mark.asyncio
async def test_bad_request_status_7_6_175_standard(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test request status not between 200-300."""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    await envoy.setup()
    await envoy.authenticate("username", "password")

    data = await envoy.update()
    assert data

    # force status 503 on /api/vi/production
    # test status results in EnvoyHTTPStatusError
    override_mock(
        mock_aioresponse, "get", "https://127.0.0.1/api/v1/production", status=503
    )

    with pytest.raises(EnvoyHTTPStatusError, match="503"):
        await envoy.update()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1


@pytest.mark.asyncio
async def test_retry_policy(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
) -> None:
    """Test envoy retry policy."""
    version = "7.6.175_with_cts"
    start_7_firmware_mock(mock_aioresponse)
    envoy = Envoy("127.0.0.1", client=test_client_session)

    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    # verify MAX_PROBE_REQUEST_ATTEMPTS are used in fw setup
    # Mock both HTTPS and HTTP since firmware code falls back to HTTP
    mock_aioresponse.get(
        "https://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )
    mock_aioresponse.get(
        "http://127.0.0.1/info",
        exception=_make_client_connector_error("Test timeoutexception"),
        repeat=True,
    )

    with pytest.raises(EnvoyFirmwareFatalCheckError):
        await envoy.setup()

    # verify probe attempts where used
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == MAX_PROBE_REQUEST_ATTEMPTS

    # restore info mock
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/info",
        status=200,
        body=await load_fixture(version, "info"),
        repeat=True,
    )

    override_mock(
        mock_aioresponse,
        "get",
        "http://127.0.0.1/info",
        status=200,
        body=await load_fixture(version, "info"),
        repeat=True,
    )
    # setup all other mocks
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # do initial probe to get updaters identified
    await envoy.probe()

    # verify DEFAULT_MAX_REQUEST_ATTEMPTS are used for update
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.1/ivp/meters",
        exception=TimeoutError("Test timeoutexception"),
        repeat=True,
    )
    # remove waits between retries
    envoy.set_retry_policy(wait_multiplier=0)

    with pytest.raises(EnvoyCommunicationError):
        await envoy.update()

    # verify custom attempts where used
    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == DEFAULT_MAX_REQUEST_ATTEMPTS

    # Add second envoy instance
    mock_aioresponse.get("https://127.0.0.2/auth/check_jwt", status=200, repeat=True)
    envoy2 = Envoy("127.0.0.2", client=test_client_session)
    await prep_envoy(mock_aioresponse, "127.0.0.2", version)
    await envoy2.setup()
    await envoy2.authenticate("username", "password")

    # disable wait between retries
    envoy2.set_retry_policy(wait_multiplier=0)
    data2 = await envoy2.update()
    assert data2

    # set retry policy to use custom retries on first envoy
    envoy.set_retry_policy(max_delay=600, max_attempts=8)
    with pytest.raises(EnvoyCommunicationError):
        await envoy.update()

    # verify custom attempts where used
    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 8

    # verify default retries are used on second envoy
    override_mock(
        mock_aioresponse,
        "get",
        "https://127.0.0.2/ivp/meters",
        exception=TimeoutError("Test timeoutexception"),
        repeat=True,
    )
    with pytest.raises(EnvoyCommunicationError):
        await envoy2.update()

    # verify default attempts were used on second envoy as well
    stats2: dict[str, Any] = envoy2.last_request_statistics
    assert "attempt_number" in stats2
    assert stats2["attempt_number"] == DEFAULT_MAX_REQUEST_ATTEMPTS


@pytest.mark.asyncio
async def test_nosession_at_probe(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test session closed at probe"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test and set known retries
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()
    envoy.probe_request.retry.wait = wait_none()

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure there was 1 attempt.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    # force session closed
    await envoy._client.close()

    with pytest.raises(
        EnvoyClientClosedError, match="Session is closed before request is issued"
    ):
        await envoy.probe()

    stats = envoy.probe_request.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1


@pytest.mark.asyncio
async def test_session_closed_at_update(
    mock_aioresponse: aioresponses, test_client_session: aiohttp.ClientSession
) -> None:
    """Test session closed at update"""
    version = "7.6.175_standard"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = Envoy("127.0.0.1", client=test_client_session)
    # remove the waits between retries for this test
    # retries are defined by MAX_PROBE_REQUEST_ATTEMPTS and MAX_PROBE_REQUEST_DELAY
    envoy._firmware._get_info.retry.wait = wait_none()

    await envoy.setup()
    await envoy.authenticate("username", "password")

    # Ensure that there was 1 attempt only.
    stats: dict[str, Any] = envoy._firmware._get_info.statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1

    assert envoy.firmware == "7.6.175"
    assert envoy.part_number == "800-00656-r06"

    await envoy.probe()

    # force session closed
    await envoy._client.close()

    with pytest.raises(
        EnvoyClientClosedError, match="Session is closed before request is issued"
    ):
        await envoy.update()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1


HISTORY_SIZE = 5
FAILURE_SIZE = 4


@pytest.mark.asyncio
@patch("pyenphase.envoy.UPDATE_HISTORY_SIZE", HISTORY_SIZE)
@patch("pyenphase.envoy.UPDATE_FAILURE_HISTORY_SIZE", FAILURE_SIZE)
async def test_retry_policy_with_continue_update(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
) -> None:
    """Test envoy retry policy with continue_update enabled."""
    version = "7.6.175_with_cts"
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    envoy = Envoy("127.0.0.1", client=test_client_session)
    await envoy.setup()
    await envoy.authenticate("username", "password")

    def _mark_raw(test: str) -> EnvoyData:
        _ = EnvoyData()
        _.raw.update({"test": test})
        return _

    # test merge before data was initialized
    with pytest.raises(ValueError):
        envoy.merge_data(EnvoyData())

    # verify update_tracker initialized
    assert envoy.last_update_result == {}

    # test update with probe that fails
    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=TimeoutError("Test Probe timeoutexception"),
        repeat=True,
    )
    with pytest.raises(
        TimeoutError,
        match="Test Probe timeoutexception",
    ):
        data = await envoy.update()

    assert (
        envoy.last_update_result["error"]
        == "Probe TimeoutError Test Probe timeoutexception"
    )
    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 0

    # reset all mocks back to fixture
    mock_aioresponse.clear()
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    await envoy.probe()
    data = await envoy.update()

    assert envoy.last_update_result["coverage"] == 100
    assert envoy.last_update_result["success"]
    assert not envoy.last_update_result["continue_update"]

    # by default continue_update is disabled
    # ctmeters collected before production / consumption
    # data and inverter collected after them should have data
    assert data.ctmeters != {}
    assert data.system_production is not None
    assert data.system_consumption is not None
    assert data.inverters
    stats = envoy.last_request_statistics
    assert not stats["on_deadline"]

    # default setting for continue_update will raise
    # timeout on single timeout with all retries used
    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=TimeoutError("Test production timeoutexception"),
        repeat=True,
    )
    with pytest.raises(
        EnvoyCommunicationError,
        match="Timeout Test production timeoutexception",
    ):
        envoy.data = None
        data = EnvoyData()
        data = await envoy.update()

    # error ended update() before envoy.data was updated
    # so envoy.data is unaltered. data was never updated
    # as update() raised
    assert envoy.data is None
    assert data == EnvoyData()

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 6
    assert stats["endpoint"] == URL_PRODUCTION_JSON
    assert not stats["on_deadline"]

    assert envoy.last_update_result["coverage"] == 25
    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["continue_update"]

    # set policy to let update continue on timeout
    # with next updater
    # results in skipping /production data
    # note that in this test time does not move on purpose
    # we want to test continuation before time is elapsed
    # and get partial update error
    result = envoy.set_retry_policy(continue_update=True, timeout=15.0)
    assert result[RetryElements.TIMEOUT] == 15.0
    assert result[RetryElements.MAX_ATTEMPTS] == DEFAULT_MAX_REQUEST_ATTEMPTS
    assert result[RetryElements.MAX_DELAY] == DEFAULT_MAX_REQUEST_DELAY
    assert not result[RetryElements.STOP_BEFORE]
    assert result[RetryElements.CONTINUE_UPDATE]
    assert not result[RetryElements.LIMIT_UPDATE_TO_DELAY]

    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=aiohttp.SocketTimeoutError("Test production timeoutexception"),
        repeat=True,
    )
    update_result = {}
    envoy.data = previous_envoy_data = _mark_raw("Empty")
    data = previous_data = _mark_raw("Blank")
    err_data = previous_error_data = _mark_raw("Error")
    try:
        data = await envoy.update()
    except EnvoyPartialUpdate as err:
        update_result = err.result
        err_data = err.partial_data

    assert update_result == envoy.last_update_result

    # update() continued till the end and production
    # data is skipped. envoy.data is not changed
    # and same as previous data set
    # as update() did raise and did not update data
    assert envoy.data == previous_envoy_data
    assert data == previous_data
    assert data != envoy.data
    assert err_data != previous_error_data

    data = err_data

    # ctmeters before production / consumption
    # and inverter after them should have data
    # production and consumption should not have data
    assert data.ctmeters != {}
    assert data.system_production is None
    assert data.system_consumption is None
    assert data.inverters

    stats = envoy.last_request_statistics
    assert not stats["on_deadline"]
    assert not envoy.last_update_result["success"]
    assert envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 75
    assert envoy.last_update_result["continue_update"]

    # verify EnvoyPartialUpdate update is caught by base classes
    with pytest.raises(
        EnvoyCommunicationError, match=r"Partial update, not all data was updated\."
    ):
        await envoy.update()

    with (
        pytest.raises(EnvoyError),
    ):
        await envoy.update()

    # test one endpoint with other retried error with
    # continue update enabled. This should raise
    # and leave data unaltered
    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=aiohttp.ClientError("Test production clienterror"),
        repeat=True,
    )
    with pytest.raises(
        EnvoyCommunicationError,
        match="aiohttp ClientError Test production clienterror",
    ):
        envoy.data = previous_envoy_data = _mark_raw("Empty")
        data = previous_data = _mark_raw("Blank")
        data = await envoy.update()

    # data is still previous data as update()
    # raises before updating envoy.data
    assert data == previous_data
    assert envoy.data == previous_envoy_data

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 6
    assert stats["endpoint"] == URL_PRODUCTION_JSON
    assert not stats["on_deadline"]

    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 25
    assert "error" in envoy.last_update_result

    # test one endpoint with other error with
    # continue update enabled. This should raise
    # and leave data unaltered
    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=OSError("Test production OSError"),
        repeat=True,
    )
    with pytest.raises(OSError):
        envoy.data = previous_envoy_data = _mark_raw("Empty")
        data = previous_data = _mark_raw("Blank")
        data = await envoy.update()

    # data is still previous data as update()
    # raises before updating envoy.data
    assert data == previous_data
    assert envoy.data == previous_envoy_data

    stats = envoy.last_request_statistics
    assert "attempt_number" in stats
    assert stats["attempt_number"] == 1
    assert stats["endpoint"] == URL_PRODUCTION_JSON
    assert not stats["on_deadline"]

    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 25
    assert envoy.last_update_result["error"] == "OSError Test production OSError"

    assert len(envoy.diagnostics["update_history"]) == HISTORY_SIZE
    assert len(envoy.diagnostics["update_failure_history"]) == FAILURE_SIZE
    assert client_timeout_as_dict(None) is None
    assert client_timeout_as_dict(45.0) == 45.0

    # set policy to let update continue with next updater
    # test all endpoint timing out which should
    # raise communicationerror and leave data unaltered
    envoy.set_retry_policy(
        max_delay=5, continue_update=True, limit_update_to_delay=False
    )
    mock_aioresponse.clear()
    mock_aioresponse.get(
        re.compile(r"https:\/\/127.0.0.1\/.+"),
        exception=aiohttp.SocketTimeoutError("Test production timeoutexception"),
        repeat=True,
    )
    # be aware that now all endpoints are set to timeout
    # for next test restore them using prep_envoy

    # timeout on all updaters will raise
    with pytest.raises(
        EnvoyCommunicationError,
        match="Timeout for all",
    ):
        envoy.data = previous_envoy_data = _mark_raw("Empty")
        data = previous_data = _mark_raw("Blank")
        data = await envoy.update()

    # data is still previous data as update()
    # raises before updating envoy.data
    assert data == previous_data
    assert envoy.data == previous_envoy_data

    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 0
    assert (
        envoy.last_update_result["error"] == "Timeout for all tried updaters (4 of 4)"
    )

    # reset all mocks back to fixture
    mock_aioresponse.clear()
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    await envoy.probe()

    # set policy to let update continue with next updater
    # test single endpoint exceeding overall time
    # which should not raise timeout but only have
    # data for endpoints before failing one
    envoy.set_retry_policy(
        max_delay=10,
        continue_update=True,
        timeout=16.0,
        max_attempts=1,
        wait_multiplier=0,
        limit_update_to_delay=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"https://127.0.0.1{URL_PRODUCTION_JSON}",
        exception=TimeoutError("Test production timeoutexception"),
        repeat=True,
    )

    # test with moving time to exceed max_delay in production updater
    update_result = {}
    with patch("time.monotonic", side_effect=itertools.count(start=100, step=0.8)):
        try:
            envoy.data = previous_envoy_data = _mark_raw("Empty")
            data = previous_data = _mark_raw("Blank")
            err_data = previous_error_data = _mark_raw("Error")
            data = await envoy.update()
        except EnvoyPartialUpdate as err:
            update_result = err.result
            err_data = err.partial_data

    # data is not updated because of the partial data raise
    assert data == previous_data
    assert envoy.data == previous_envoy_data
    assert data != envoy.data
    assert err_data != previous_error_data

    data = err_data

    assert update_result == envoy.last_update_result
    assert data.ctmeters != {}
    assert data.system_production is None
    assert data.system_consumption is None
    assert data.inverters == {}

    # one out of 4 updaters has data
    assert not envoy.last_update_result["success"]
    assert envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 25

    stats = envoy.last_request_statistics
    assert stats["on_deadline"]

    envoy.set_retry_policy(
        max_delay=10,
        continue_update=True,
        timeout=14.0,
        max_attempts=1,
        wait_multiplier=0,
        limit_update_to_delay=True,
    )

    # test with moving time and timeout in production updater
    update_result = {}
    with patch("time.monotonic", side_effect=itertools.count(start=100, step=0.2)):
        try:
            envoy.data = previous_envoy_data = _mark_raw("Empty")
            data = previous_data = _mark_raw("Blank")
            err_data = previous_error_data = _mark_raw("Error")
            data = await envoy.update()
        except EnvoyPartialUpdate as err:
            update_result = err.result
            err_data = err.partial_data

    # data is previous data as update()
    # raises after before updating envoy.data
    # data is not updated because of the raise
    # err.partila_data has the partial data collected
    assert data == previous_data
    assert envoy.data == previous_envoy_data
    assert data != envoy.data
    assert err_data != previous_error_data

    data = err_data

    assert update_result == envoy.last_update_result

    # only production/consumption have missing data
    assert data.ctmeters != {}
    assert data.system_production is None
    assert data.system_consumption is None
    assert data.inverters != {}
    # 3 out of 4 updaters has data
    assert not envoy.last_update_result["success"]
    assert envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 75

    # override configured settings so that first updater find time already expired
    update_result = {}
    with (
        patch("time.monotonic", side_effect=itertools.count(start=100, step=5)),
        pytest.raises(
            EnvoyCommunicationError, match="Update deadline reached, updater count"
        ),
    ):
        envoy.data = previous_envoy_data = _mark_raw("Empty")
        data = previous_data = _mark_raw("Blank")
        data = await envoy.update(
            max_delay=3,
            max_attempts=2,
            continue_update=True,
            limit_update_to_delay=True,
        )

    assert data == previous_data
    assert envoy.data == previous_envoy_data
    assert data != envoy.data

    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 0
    assert (
        envoy.last_update_result["error"]
        == "Update deadline reached, updater count: 4, started: 1 of which success: 0, time-outs: 1"
    )
    assert (
        envoy.last_update_result["updaters"]["EnvoyMetersUpdater"]["status"]
        == "deadline"
    )
    assert envoy.last_update_result["settings"]["max_delay"] == 3
    assert envoy.last_update_result["settings"]["max_attempts"] == 2
    stats = envoy.last_request_statistics
    assert stats["on_deadline"]

    # reset all mocks back to fixture
    mock_aioresponse.clear()
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    await envoy.probe()

    # configure test that second request find time already expired
    envoy.set_retry_policy(
        max_delay=20,
        continue_update=True,
        timeout=14.1,
        max_attempts=1,
        wait_multiplier=0,
        limit_update_to_delay=True,
    )

    update_result = {}
    with (
        patch(
            "time.monotonic",
            side_effect=itertools.chain(
                itertools.accumulate(
                    [0, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01], initial=100
                ),
                itertools.count(103, 5),
            ),
        ),
    ):
        try:
            envoy.data = previous_envoy_data = _mark_raw("Empty")
            data = previous_data = _mark_raw("Blank")
            err_data = previous_error_data = _mark_raw("Error")
            data = await envoy.update()
        except EnvoyPartialUpdate as err:
            update_result = err.result
            err_data = err.partial_data

    assert data == previous_data
    assert envoy.data == previous_envoy_data
    assert data != envoy.data

    merged_data = envoy.merge_data(err_data)
    # only meters has data
    assert merged_data.ctmeters != {}
    assert merged_data.system_production is None
    assert merged_data.system_consumption is None
    assert merged_data.inverters == {}

    assert not envoy.last_update_result["success"]
    assert envoy.last_update_result["partial"]
    assert envoy.last_update_result["coverage"] == 25
    # second updater failing, first should be done, second deadline
    assert (
        envoy.last_update_result["error"]
        == "Update deadline reached, updater count: 4, started: 2 of which success: 1, time-outs: 1"
    )
    assert (
        envoy.last_update_result["updaters"]["EnvoyMetersUpdater"]["status"] == "done"
    )
    assert (
        envoy.last_update_result["updaters"]["EnvoyProductionJsonUpdater"]["status"]
        == "deadline"
    )
    diagnostics = envoy.diagnostics
    assert diagnostics["update_history"]
    assert diagnostics["update_failure_history"]
    assert (
        diagnostics["update_history"][-1] == diagnostics["update_failure_history"][-1]
    )
    assert diagnostics["update_failure_history"][-1] == envoy.last_update_result

    assert (
        envoy.last_update_result["error"]
        == "Update deadline reached, updater count: 4, started: 2 of which success: 1, time-outs: 1"
    )

    stats = envoy.last_request_statistics
    assert stats["on_deadline"]

    # test with asyncio CancelledError
    with (
        patch("time.monotonic", side_effect=itertools.count(start=100, step=1)),
        patch(
            "pyenphase.envoy.EnvoyMetersUpdater.update",
            side_effect=CancelledError,
        ),
        pytest.raises(
            CancelledError,
        ),
    ):
        data = await envoy.update()

    assert "CancelledError" in envoy.diagnostics["update_failure_history"][-1]["error"]

    # previous update failed, verify request does not use stale contextvars
    envoy.set_retry_policy(
        max_delay=DEFAULT_MAX_REQUEST_DELAY,
        max_attempts=DEFAULT_MAX_REQUEST_ATTEMPTS,
    )
    result = await envoy.request(endpoint=URL_PRODUCTION_JSON)
    stats = envoy.last_request_statistics
    assert not stats["on_deadline"]
    assert stats["attempt_number"] == 1
    assert stats["max_attempts"] == DEFAULT_MAX_REQUEST_ATTEMPTS
    assert stats["max_delay"] == DEFAULT_MAX_REQUEST_DELAY

    current_stats = envoy.last_request_statistics

    envoy.set_retry_policy(
        max_delay=20,
        continue_update=False,
        timeout=13.9,
        max_attempts=5,
        wait_multiplier=0,
        limit_update_to_delay=False,
    )

    # test EnvoyDeadlineExceeded is handled if not continue_request
    with (
        patch("time.monotonic", side_effect=itertools.count(start=100, step=1)),
        patch(
            "pyenphase.envoy.EnvoyMetersUpdater.update",
            side_effect=EnvoyDeadlineExceeded(
                "test deadline passed in non continue mode"
            ),
        ),
        pytest.raises(
            EnvoyCommunicationError,
            match="EnvoyDeadlineExceeded test deadline passed in non continue mode",
        ),
    ):
        data = await envoy.update()

    # update never started a requests, stats are unchanged
    assert envoy.last_request_statistics == current_stats

    envoy.set_retry_policy(
        max_delay=3,
        continue_update=True,
        timeout=14.2,
        max_attempts=1,
        wait_multiplier=0,
        limit_update_to_delay=True,
    )
    # test last update result returns no success if no updaters
    update_result = {}
    with (
        patch.object(envoy, "_updaters", []),
    ):
        envoy.data = previous_envoy_data = _mark_raw("Empty")
        data = previous_data = _mark_raw("Blank")
        data = await envoy.update()

    assert data != previous_data
    assert envoy.data != previous_envoy_data
    assert data == envoy.data

    assert not envoy.last_update_result["success"]
    assert not envoy.last_update_result["partial"]
    assert not envoy.last_update_result["coverage"]
    assert envoy.last_update_result["updaters"] == {}
    assert envoy.last_update_result["settings"] == envoy.set_retry_policy()
    assert envoy.last_update_result["error"] == "No updaters registered"
    # update never started a requests, stats are unchanged
    assert envoy.last_request_statistics == current_stats

    # test stop_after_delay is used
    envoy.set_retry_policy(
        max_delay=3,
        continue_update=True,
        timeout=13.8,
        max_attempts=1,
        wait_multiplier=0,
        stop_before=False,
        limit_update_to_delay=True,
    )

    # catch the retry methods
    interceptor = retry_calls()
    with (
        patch("time.monotonic", side_effect=itertools.count(start=100, step=0.2)),
        patch("pyenphase.envoy.stop_after_delay", new=interceptor.patched_after),
        patch("pyenphase.envoy.stop_before_delay", new=interceptor.patched_before),
        pytest.raises(
            EnvoyPartialUpdate, match=r"Partial update, not all data was updated\."
        ),
    ):
        data = await envoy.update()

    # verify retry calls against parameters
    assert interceptor.after_calls > 0
    assert interceptor.before_calls == 0

    # test stop_delay_delay is used
    envoy.set_retry_policy(
        max_delay=3,
        continue_update=True,
        timeout=13.8,
        max_attempts=3,
        wait_multiplier=0,
        stop_before=True,
        limit_update_to_delay=True,
    )

    # catch the retry methods
    interceptor = retry_calls()
    with (
        patch("time.monotonic", side_effect=itertools.count(start=100, step=0.2)),
        patch("pyenphase.envoy.stop_after_delay", new=interceptor.patched_after),
        patch("pyenphase.envoy.stop_before_delay", new=interceptor.patched_before),
        pytest.raises(
            EnvoyPartialUpdate, match=r"Partial update, not all data was updated\."
        ),
    ):
        data = await envoy.update()

    # verify retry calls against parameters
    assert interceptor.after_calls == 0
    assert interceptor.before_calls > 0


class retry_calls:
    """Tenacity retry call interceptor."""

    def __init__(self):
        self.after_calls: int = 0
        self.before_calls: int = 0

    def patched_after(self, max_delay: int) -> stop_after_delay:
        self.after_calls += 1
        return stop_after_delay(max_delay=max_delay)

    def patched_before(self, max_delay: int) -> stop_before_delay:
        self.before_calls += 1
        return stop_before_delay(max_delay=max_delay)
