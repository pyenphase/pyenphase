"""Test specific envoy firmware issues post v7."""

import logging
from copy import deepcopy
from typing import Any

import aiohttp
import pytest
from aioresponses import aioresponses

from pyenphase.const import PhaseNames
from pyenphase.envoy import SupportedFeatures
from pyenphase.exceptions import EnvoyAuthenticationRequired, EnvoyClientClosedError
from pyenphase.ssl import NO_VERIFY_SSL_CONTEXT

from .common import (
    endpoint_fixture_file,
    endpoint_path,
    get_mock_envoy,
    load_json_fixture,
    override_mock,
    prep_envoy,
    start_7_firmware_mock,
    updater_features,
)

LOGGER = logging.getLogger(__name__)


@pytest.mark.parametrize(
    (
        "version",
        "part_number",
        "updaters",
        "watts_now",
        "watt_hours_today",
        "watt_hours_last_7_days",
        "watt_hours_lifetime",
    ),
    [
        (
            "8.2.4264_metered_noct",
            "800-00554-r03",
            {
                "EnvoyApiV1ProductionInvertersUpdater": SupportedFeatures.INVERTERS,
                "EnvoyProductionJsonFallbackUpdater": SupportedFeatures.PRODUCTION,
                "EnvoyTariffUpdater": SupportedFeatures.TARIFF,
            },
            5521,
            70,
            1521,
            32465106,
        ),
        (
            "7.6.114_without_cts",
            "800-00656-r06",
            {
                "EnvoyApiV1ProductionInvertersUpdater": SupportedFeatures.INVERTERS,
                "EnvoyApiV1ProductionUpdater": SupportedFeatures.PRODUCTION,
            },
            586,
            10363,
            101742,
            1544282,
        ),
        (
            "7.3.466_metered_disabled_cts",
            "800-00654-r08",
            {
                "EnvoyApiV1ProductionInvertersUpdater": SupportedFeatures.INVERTERS,
                "EnvoyProductionJsonFallbackUpdater": SupportedFeatures.PRODUCTION,
                "EnvoyTariffUpdater": SupportedFeatures.TARIFF,
            },
            751,
            4425,
            111093,
            702919,
        ),
        (
            "8.3.5422_standard-no-eim",
            "800-00656-r06",
            {
                "EnvoyDeviceDataInvertersUpdater": SupportedFeatures.INVERTERS
                | SupportedFeatures.DETAILED_INVERTERS,
                "EnvoyProductionJsonFallbackUpdater": SupportedFeatures.PRODUCTION,
                "EnvoyTariffUpdater": SupportedFeatures.TARIFF,
            },
            51,
            0,
            0,
            651725,
        ),
    ],
    ids=[
        "8.2.4264_metered_noct",
        "7.6.114_without_cts",
        "7.3.466_metered_disabled_cts",
        "8.3.5422_standard-no-eim",
    ],
)
@pytest.mark.asyncio
async def test_metered_noct(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
    version: str,
    part_number: str,
    updaters: dict[str, SupportedFeatures],
    caplog: pytest.LogCaptureFixture,
    watts_now: int,
    watt_hours_today: int,
    watt_hours_last_7_days: int,
    watt_hours_lifetime: int,
) -> None:
    """Verify metered without CT production data with pre and post 8.2.4264 firmware."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    caplog.set_level(logging.DEBUG)

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None

    assert updater_features(envoy._updaters) == updaters
    assert envoy.part_number == part_number
    assert envoy.phase_count == 1

    assert not data.system_consumption
    assert envoy.ct_meter_count == 0
    assert envoy.phase_mode is None
    assert envoy.consumption_meter_type is None
    assert not data.system_consumption_phases
    assert not data.system_production_phases
    assert data.system_production is not None
    assert data.system_production.watts_now == watts_now
    assert data.system_production.watt_hours_today == watt_hours_today
    assert data.system_production.watt_hours_last_7_days == watt_hours_last_7_days
    assert data.system_production.watt_hours_lifetime == watt_hours_lifetime


@pytest.mark.parametrize(
    "version",
    [
        "8.2.4264_metered_noct",
        "7.6.114_without_cts",
        "7.3.466_metered_disabled_cts",
    ],
    ids=[
        "8.2.4264_metered_noct",
        "7.6.114_without_cts",
        "7.3.466_metered_disabled_cts",
    ],
)
@pytest.mark.asyncio
async def test_client_session_close(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
    version: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test client session close."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)
    caplog.set_level(logging.DEBUG)

    # pass aiohttp client session for envoy to use
    envoy = await get_mock_envoy(client_session=test_client_session)
    data = envoy.data
    assert data is not None
    client1 = envoy.current_client
    assert not client1.closed
    # it's our client, pyenphase will not close it on close
    await envoy.close()
    assert not client1.closed
    # close our client ourself
    await client1.close()
    assert envoy.current_client.closed

    # test with pyenphase internal created client
    envoy2 = await get_mock_envoy(client_session=None)
    data = envoy2.data
    assert data is not None
    client2 = envoy2.current_client
    assert not client2.closed
    # it's pyenphase's client, it will close it on close
    await envoy2.close()
    assert client2.closed

    # test closure on client replacement of internal client
    envoy3 = await get_mock_envoy(client_session=None)
    data = envoy3.data
    assert data is not None
    client3 = envoy3.current_client
    assert not client3.closed

    # replace current client, test_client was previously closed
    with pytest.raises(EnvoyClientClosedError, match="Specified client is closed"):
        await envoy3.new_client(new_client=client1)
    assert not client3.closed

    timeout = aiohttp.ClientTimeout(total=5.0, connect=1.0, sock_read=1.0)
    connector = aiohttp.TCPConnector(ssl=NO_VERIFY_SSL_CONTEXT)
    session = aiohttp.ClientSession(timeout=timeout, connector=connector)
    await envoy3.new_client(new_client=session)

    # old client should be closed as it was pyenphase internal
    assert client3.closed
    # verify new one
    client4 = envoy3.current_client
    assert not client4.closed
    # exercise setup to use new client
    await envoy3.setup()
    # can't close this one as it's ours
    await envoy3.close()
    assert not client4.closed

    # replace current client. should not close old client
    await envoy3.new_client()
    client5 = envoy3.current_client
    assert client5 is not None
    assert not client5.closed
    assert not client4.closed

    # replace current client with same one should not close current client
    await envoy3.new_client(client5)
    assert not client5.closed
    assert envoy3._firmware._client is client5

    await envoy3.close()
    assert client5.closed
    assert not client4.closed
    await client4.close()
    assert client4.closed


@pytest.mark.parametrize(
    "version",
    [
        "7.3.130_no_consumption",
    ],
    ids=[
        "7.3.130_no_consumption",
    ],
)
@pytest.mark.asyncio
async def test_early_v7_with_all_401(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
    version: str,
) -> None:
    """Test early v7 startup where several probe endpoints return auth-required."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    # endpoints return 401 on early v7 firmwares
    for endpoint in [
        "production.json?details=1",
        "production",
        "ivp/pdm/device_data",
        "api/v1/production/inverters",
        "ivp/ensemble/inventory",
        "admin/lib/tariff",
    ]:
        override_mock(
            mock_aioresponse,
            "get",
            f"https://127.0.0.1/{endpoint}",
            exception=EnvoyAuthenticationRequired("Test early v7 401"),
            repeat=True,
            payload=[],
        )

    envoy = await get_mock_envoy(client_session=test_client_session)
    assert updater_features(envoy._updaters) == {
        "EnvoyApiV1ProductionUpdater": SupportedFeatures.PRODUCTION,
        "EnvoyMetersUpdater": SupportedFeatures.DUALPHASE | SupportedFeatures.CTMETERS,
    }


@pytest.mark.parametrize(
    (
        "version",
        "cons_watts_now",
        "cons_watt_hours_today",
        "cons_watt_hours_last_7_days",
        "cons_watt_hours_lifetime",
    ),
    [
        (
            "8.3.5433_tot_is_net_cons",
            428 + 357,
            5649402,
            5649402,
            5649402 + 14405465,
        ),
        (
            "8.3.5167_3rd-pv",
            325,
            8958,
            0,
            253002,
        ),
        (
            "8.2.4345_with_device_data",
            1014,
            14566,
            136895,
            1008080,
        ),
        (
            "8.2.4286_with_3cts_and_battery_split",
            8885,
            0,
            0,
            15113474,
        ),
        (
            "7.6.175_with_cts",
            477,
            19904,
            5,
            5145154,
        ),
    ],
    ids=[
        "8.3.5433_tot_is_net_cons",
        "8.3.5167_3rd-pv",
        "8.2.4345_with_device_data",
        "8.2.4286_with_3cts_and_battery_split",
        "7.6.175_with_cts",
    ],
)
@pytest.mark.asyncio
async def test_metered_cons_is_not_net(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
    version: str,
    cons_watts_now: int,
    cons_watt_hours_today: int,
    cons_watt_hours_last_7_days: int,
    cons_watt_hours_lifetime: int,
) -> None:
    """Verify consumption data is correct, 8.3.5433 needs correction. Phase data is tested in test_endpoints."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None

    assert data.system_consumption
    assert envoy.consumption_meter_type
    assert data.system_production
    assert data.system_consumption.watts_now == cons_watts_now
    assert data.system_consumption.watt_hours_today == cons_watt_hours_today
    assert data.system_consumption.watt_hours_last_7_days == cons_watt_hours_last_7_days
    assert data.system_consumption.watt_hours_lifetime == cons_watt_hours_lifetime


@pytest.mark.parametrize(
    "version",
    [
        "8.3.5433_tot_is_net_cons",
    ],
    ids=[
        "8.3.5433_tot_is_net_cons",
    ],
)
@pytest.mark.asyncio
async def test_cons_is_not_net_full_phase_cov(
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
    version: str,
) -> None:
    """Finalize COV for metered 8.3.5433 force phase skipped paths."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(mock_aioresponse, "127.0.0.1", version)

    full_host = endpoint_path(version, "127.0.0.1")

    # force difference in one phase so it;s skipped as not repairable and left unchanged
    production_json = await load_json_fixture(
        version, endpoint_fixture_file("/production.json?details=1")
    )
    original_json = deepcopy(production_json)
    production_json["consumption"][0]["lines"][1]["wNow"] = 27000

    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json",
        status=200,
        payload=production_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json?details=1",
        status=200,
        payload=production_json,
        repeat=True,
    )

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None
    assert data.system_consumption is not None
    assert data.system_net_consumption is not None
    assert data.system_production is not None
    assert data.system_consumption_phases is not None
    assert data.system_net_consumption_phases is not None
    assert data.system_production_phases is not None
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    assert (
        data.system_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        == data.system_net_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        + data.system_production_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
    )
    assert data.system_consumption_phases[PhaseNames.PHASE_2].watts_now == 27000  # type: ignore

    # run test with single phase active,
    # we're tested that the single phase data is present
    meter_json: Any = await load_json_fixture(
        version, endpoint_fixture_file("/ivp/meters")
    )
    meter_json[0]["phaseCount"] = 1
    meter_json[1]["phaseCount"] = 1
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/ivp/meters",
        status=200,
        payload=meter_json,
        repeat=True,
    )
    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None

    assert data.system_consumption
    assert data.system_net_consumption
    assert data.system_production
    # validate agg data is corrected
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    assert data.system_consumption_phases
    assert data.system_net_consumption_phases
    assert data.system_production_phases
    assert len(data.system_consumption_phases) == 1
    assert len(data.system_net_consumption_phases) == 1
    assert len(data.system_production_phases) == 1
    # validate single l1 phase is corrected
    assert (
        data.system_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        == data.system_net_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        + data.system_production_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
    )

    # run test with missing net-consumption phases
    del production_json["consumption"][1]["lines"]

    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json",
        status=200,
        payload=production_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json?details=1",
        status=200,
        payload=production_json,
        repeat=True,
    )

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None

    assert data.system_consumption
    assert data.system_net_consumption
    assert data.system_production
    # validate agg data is corrected
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    assert data.system_consumption_phases
    assert not data.system_net_consumption_phases
    assert data.system_production_phases
    assert len(data.system_production_phases) == 1
    assert len(data.system_consumption_phases) == 1
    # consumption phase data is uncorrected
    assert data.system_consumption_phases[PhaseNames.PHASE_1].watts_now == round(  # type: ignore
        original_json["consumption"][0]["lines"][0]["wNow"]
    )

    # run test with missing total-consumption and net-consumption phases
    del production_json["consumption"][0]["lines"]

    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json",
        status=200,
        payload=production_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json?details=1",
        status=200,
        payload=production_json,
        repeat=True,
    )

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None

    assert data.system_consumption
    assert data.system_net_consumption
    assert data.system_production
    # validate agg data is correceted
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    assert not data.system_consumption_phases
    assert not data.system_net_consumption_phases
    assert data.system_production_phases
    assert len(data.system_production_phases) == 1

    # run test with missing production phases
    # restore total and net consumption data
    production_json = await load_json_fixture(
        version, endpoint_fixture_file("/production.json?details=1")
    )
    del production_json["production"][1]["lines"]

    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json",
        status=200,
        payload=production_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json?details=1",
        status=200,
        payload=production_json,
        repeat=True,
    )

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data

    assert data
    assert data.system_consumption
    assert data.system_net_consumption
    assert data.system_production
    # validate agg data is corrected
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    assert data.system_consumption_phases
    assert data.system_net_consumption_phases
    assert not data.system_production_phases
    assert len(data.system_net_consumption_phases) == 1
    # consumption phase data is uncorrected
    assert data.system_consumption_phases[PhaseNames.PHASE_1].watts_now == round(  # type: ignore
        original_json["consumption"][0]["lines"][0]["wNow"]
    )

    # back to 2 phase system
    meter_json[0]["phaseCount"] = 2
    meter_json[1]["phaseCount"] = 2
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/ivp/meters",
        status=200,
        payload=meter_json,
        repeat=True,
    )
    # run test with missing individual production phases
    production_json = await load_json_fixture(
        version, endpoint_fixture_file("/production.json?details=1")
    )
    del production_json["production"][1]["lines"][2]
    del production_json["production"][1]["lines"][1]

    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json",
        status=200,
        payload=production_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}/production.json?details=1",
        status=200,
        payload=production_json,
        repeat=True,
    )

    envoy = await get_mock_envoy(test_client_session)
    data = envoy.data
    assert data is not None
    assert data.system_consumption is not None
    assert data.system_net_consumption is not None
    assert data.system_production is not None
    assert data.system_consumption_phases is not None
    assert data.system_net_consumption_phases is not None
    assert data.system_production_phases is not None
    # agg data corrected
    assert (
        data.system_consumption.watts_now
        == data.system_net_consumption.watts_now + data.system_production.watts_now
    )
    # phase 1 data corrected
    assert (
        data.system_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        == data.system_net_consumption_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
        + data.system_production_phases[PhaseNames.PHASE_1].watts_now  # type: ignore
    )
    assert data.system_consumption_phases[PhaseNames.PHASE_2]
    # consumption phase data phase 2 is uncorrected
    assert data.system_consumption_phases[PhaseNames.PHASE_2].watts_now == round(  # type: ignore
        original_json["consumption"][0]["lines"][1]["wNow"]
    )
