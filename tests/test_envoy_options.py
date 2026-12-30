"""Test Envoy options."""

import logging
from typing import Any

import aiohttp
import pytest
from aioresponses import aioresponses

from pyenphase.const import (
    ENDPOINT_URL_METERS,
    URL_PRODUCTION,
    URL_PRODUCTION_JSON,
    URL_PRODUCTION_V1,
)
from pyenphase.envoy import (
    EnvoyData,
    EnvoyOptions,
    EnvoyProbeFailed,
    SupportedFeatures,
)

from .common import (
    endpoint_fixture_file,
    endpoint_path,
    get_mock_envoy,
    load_json_fixture,
    load_json_list_fixture,
    override_mock,
    prep_envoy,
    start_7_firmware_mock,
)

LOGGER = logging.getLogger(__name__)


def assert_api_v1(
    envoy_data: EnvoyData, json_data: dict[str, Any], present: bool
) -> None:
    """Assert /api/v1/production data."""
    assert envoy_data
    assert "/production.json?details=1" not in envoy_data.raw
    assert "/production.json" not in envoy_data.raw
    assert "/production" not in envoy_data.raw
    if present:
        assert URL_PRODUCTION_V1 in envoy_data.raw
        assert envoy_data.system_production
        assert envoy_data.system_production.watts_now == round(json_data["wattsNow"], 0)
        assert envoy_data.system_production.watt_hours_today == round(
            json_data["wattHoursToday"], 0
        )
        assert envoy_data.system_production.watt_hours_last_7_days == round(
            json_data["wattHoursSevenDays"], 0
        )
        assert envoy_data.system_production.watt_hours_lifetime == round(
            json_data["wattHoursLifetime"], 0
        )
    else:
        assert URL_PRODUCTION_V1 not in envoy_data.raw
        assert envoy_data.system_production is None
        assert envoy_data.system_consumption is None
        assert envoy_data.system_net_consumption is None


@pytest.mark.parametrize(
    ("version", "fallback_version", "probe_raise", "reports_metering"),
    [
        # v8 with prod and cons ct
        pytest.param("8.3.5169_ACB_inventory", "", False, False, id="acb_inventory_v8"),
        # v8 has no cons ct
        pytest.param("8.3.5289_modGone", "", False, False, id="mod_gone_v8"),
        # v7 with prod and cons ct
        pytest.param(
            "8.3.5169_ACB_inventory", "7.99.99", False, False, id="acb_inventory_v7"
        ),
        # v7 has no cons ct
        pytest.param("8.3.5289_modGone", "7.3.0", False, False, id="mod_gone_v7"),
        # v8 with prod and cons ct, enable probe raise
        pytest.param(
            "8.3.5169_ACB_inventory", "", True, True, id="acb_inventory_v8_raise"
        ),
        # v8 has no cons ct, enable probe raise
        pytest.param("8.3.5289_modGone", "", True, True, id="mod_gone_v8_raise"),
    ],
)
@pytest.mark.asyncio
async def test_envoy_no_solar_option(
    version: str,
    fallback_version: str,
    probe_raise: bool,
    reports_metering: bool,
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
) -> None:
    """Test NO_SOLAR envoy_options."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(
        mock_aioresponse,
        "127.0.0.1",
        version,
        target_firmware=fallback_version or None,
    )
    full_host = endpoint_path(version, "127.0.0.1")
    raise_option = (
        EnvoyOptions.ENABLE_PRODUCTION_PROBE_RAISE if probe_raise else EnvoyOptions(0)
    )
    # test standard mode
    envoy = await get_mock_envoy(
        test_client_session,
        v2_acb_mode=False,
        envoy_options=raise_option,
    )

    data = envoy.data
    assert data
    assert URL_PRODUCTION_JSON in data.raw
    assert URL_PRODUCTION_V1 not in data.raw
    assert SupportedFeatures.PRODUCTION in envoy.supported_features

    prod_json = await load_json_fixture(
        version, endpoint_fixture_file(URL_PRODUCTION_JSON)
    )
    assert data.system_production
    assert data.system_production.watts_now == round(
        prod_json["production"][1]["wNow"], 0
    )
    assert data.system_production.watt_hours_today == round(
        prod_json["production"][1]["whToday"], 0
    )
    assert data.system_production.watt_hours_last_7_days == round(
        prod_json["production"][1]["whLastSevenDays"], 0
    )
    assert data.system_production.watt_hours_lifetime == round(
        prod_json["production"][1]["whLifetime"], 0
    )

    # If no /production then verify fallback to /api/v1/production
    # unless probe raise is set
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION_JSON}",
        status=404,
        payload=None,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION}",
        status=404,
        payload=None,
        repeat=True,
    )
    did_raise = False
    v1_prod_json = await load_json_fixture(
        version, endpoint_fixture_file(URL_PRODUCTION_V1)
    )
    try:
        await envoy.probe()
        data = await envoy.update()
        assert not envoy.supported_features & SupportedFeatures.METERING
        assert envoy.supported_features & SupportedFeatures.PRODUCTION
        assert envoy.supported_features & SupportedFeatures.CTMETERS
        assert data
        assert_api_v1(data, v1_prod_json, present=True)
    except EnvoyProbeFailed:
        did_raise = True

    # if probe raise is on it should raise and not raise if probe_raise is not on
    assert (probe_raise and did_raise) or (not probe_raise and not did_raise)

    # Without any production endpoint probe will raise because it did not find any production
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION_V1}",
        status=404,
        payload=None,
        repeat=True,
    )
    with pytest.raises(EnvoyProbeFailed):
        await envoy.probe()

    # if test expects metering for production updater reported it
    # should be there and not of not expected
    assert (
        reports_metering and envoy.supported_features & SupportedFeatures.METERING
    ) or (
        not reports_metering
        and not envoy.supported_features & SupportedFeatures.METERING
    )
    assert envoy.supported_features & SupportedFeatures.PRODUCTION
    assert envoy.supported_features & SupportedFeatures.CTMETERS

    # In NO_SOLAR mode it can run without /production and /api/v1/production
    envoy = await get_mock_envoy(
        test_client_session,
        v2_acb_mode=False,
        envoy_options=EnvoyOptions.NO_SOLAR | raise_option,
    )

    data = envoy.data
    assert data
    assert SupportedFeatures.PRODUCTION not in envoy.supported_features
    assert_api_v1(data, v1_prod_json, present=False)

    # typically /api/v1/production will reply for no_solar envoy
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION_V1}",
        status=200,
        payload=v1_prod_json,
        repeat=True,
    )

    await envoy.probe()
    data = await envoy.update()
    assert data
    assert SupportedFeatures.PRODUCTION in envoy.supported_features
    assert_api_v1(data, v1_prod_json, present=True)

    # Even if /production endpoint would reply, it will be ignored in NO_SOLAR mode
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION_JSON}",
        status=200,
        payload=prod_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION}",
        status=200,
        payload=prod_json,
        repeat=True,
    )
    override_mock(
        mock_aioresponse,
        "get",
        f"{full_host}{URL_PRODUCTION_V1}",
        status=404,
        payload=None,
        repeat=True,
    )
    await envoy.probe()
    data = await envoy.update()
    assert data
    assert SupportedFeatures.PRODUCTION not in envoy.supported_features
    assert_api_v1(data, v1_prod_json, present=False)

    # verify /production was actually mocked in previous test
    request_result = await envoy._json_request(URL_PRODUCTION_JSON, None)
    assert request_result == prod_json


@pytest.mark.parametrize(
    (
        "version",
        "fallback_version",
        "should_raise",
        "test_with_prod_json_fail",
        "test_with_prod_fail",
        "test_with_meters_fail",
        "test_disabled_ct",
        "test_disabled_prod_ct",
        "features",
    ),
    [
        # v8 with prod and cons ct, prod fail should raise
        pytest.param(
            "8.3.5169_ACB_inventory",
            "",  # "fallback_version",
            True,  # "should_raise",
            True,  # "test_with_prod_json_fail"
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            None,
            id="acb_inventory",
        ),
        # v8 has no cons ct, prod fail should raise
        pytest.param(
            "8.3.5289_modGone",
            "",  # "fallback_version",
            True,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            None,
            id="mod_gone",
        ),
        # v7 with prod and cons ct, prod fail noraise
        pytest.param(
            "8.3.5169_ACB_inventory",
            "7.99.99",  # "fallback_version",
            False,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.METERING
            | SupportedFeatures.TOTAL_CONSUMPTION
            | SupportedFeatures.NET_CONSUMPTION
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.TARIFF
            | SupportedFeatures.CTMETERS
            | SupportedFeatures.ACB
            | SupportedFeatures.DETAILED_INVERTERS,
            id="acb_inventory_v7",
        ),
        # v7 has no cons ct, prod fail no raise
        pytest.param(
            "8.3.5289_modGone",
            "7.3.1",  # "fallback_version",
            False,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.METERING
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.TARIFF
            | SupportedFeatures.CTMETERS
            | SupportedFeatures.DETAILED_INVERTERS,
            id="mod_gone_v7",
        ),
        # v8 with prod and cons ct with both prod and meters fail should raise
        pytest.param(
            "8.3.5169_ACB_inventory",
            "",  # "fallback_version",
            True,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            True,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            None,
            id="acb_inventory_mtr",
        ),
        # v8 has no cons ct with both prod and meters fail should raise
        pytest.param(
            "8.3.5289_modGone",
            "",  # "fallback_version",
            True,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            True,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            None,
            id="mod_gone_mtr",
        ),
        # v8 with removed ct, failed prod, disabled ct no raise
        pytest.param(
            "8.3.5289_modGone",
            "",  # "fallback_version",
            False,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            True,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.METERING
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.TARIFF
            | SupportedFeatures.DETAILED_INVERTERS,
            id="mod_gone_nomtr",
        ),
        # v8 with production.json ok /production fail, no raise
        pytest.param(
            "8.3.5289_modGone",
            "",  # "fallback_version",
            False,  # "should_raise",
            False,  # "test_with_prod_json_fail",
            True,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.METERING
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.CTMETERS
            | SupportedFeatures.TARIFF
            | SupportedFeatures.DETAILED_INVERTERS,
            id="mod_gone_noprdjson",
        ),
        # v8 no ct, prod fail, no raise
        pytest.param(
            "8.2.4264_metered_noct",
            "",  # "fallback_version",
            False,  # "should_raise",
            True,  # "test_with_prod_json_fail",
            False,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            False,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.TARIFF,
            id="mtr_noct",
        ),
        # Consumption CT only, eim production activeCount: 0, /production returns 404, no raise
        pytest.param(
            "8.3.5169_ACB_inventory",
            "",  # "fallback_version",
            False,  # "should_raise",
            False,  # "test_with_prod_json_fail",
            True,  # "test_with_prod_fail",
            False,  # "test_with_meters_fail",
            False,  # "test_disabled_ct",
            True,  # "test_disabled_prod_ct",
            SupportedFeatures.INVERTERS
            | SupportedFeatures.TOTAL_CONSUMPTION
            | SupportedFeatures.NET_CONSUMPTION
            | SupportedFeatures.PRODUCTION
            | SupportedFeatures.TARIFF
            | SupportedFeatures.CTMETERS
            | SupportedFeatures.ACB
            | SupportedFeatures.DETAILED_INVERTERS,
            id="mtr_consct_actcount0",
        ),
    ],
)
@pytest.mark.asyncio
async def test_envoy_enable_production_probe_raise(
    version: str,
    fallback_version: str,
    should_raise: bool,
    features: SupportedFeatures,
    test_with_prod_json_fail: bool,
    test_with_prod_fail: bool,
    test_with_meters_fail: bool,
    test_disabled_ct: bool,
    test_disabled_prod_ct: bool,
    mock_aioresponse: aioresponses,
    test_client_session: aiohttp.ClientSession,
) -> None:
    """Test ENABLE_PRODUCTION_PROBE_RAISE."""
    start_7_firmware_mock(mock_aioresponse)
    await prep_envoy(
        mock_aioresponse,
        "127.0.0.1",
        version,
        target_firmware=fallback_version or None,
    )
    full_host = endpoint_path(version, "127.0.0.1")
    raise_option = EnvoyOptions.ENABLE_PRODUCTION_PROBE_RAISE
    meter_json = await load_json_list_fixture(
        version, endpoint_fixture_file(ENDPOINT_URL_METERS)
    )
    if test_disabled_ct:
        meter_json[0]["state"] = "disabled"
        meter_json[1]["state"] = "disabled"
    prod_json = None
    if test_disabled_prod_ct:
        prod_json = await load_json_fixture(
            version, endpoint_fixture_file(URL_PRODUCTION_JSON)
        )
        meter_json[0]["state"] = "disabled"
        prod_json["production"][1]["activeCount"] = 0

    # test standard mode with production data
    envoy = await get_mock_envoy(test_client_session, v2_acb_mode=False)

    data = envoy.data
    assert data
    assert URL_PRODUCTION_JSON in data.raw
    assert URL_PRODUCTION_V1 not in data.raw
    assert SupportedFeatures.PRODUCTION in envoy.supported_features

    # prep requested test
    if test_with_meters_fail:
        override_mock(
            mock_aioresponse,
            "get",
            f"{full_host}{ENDPOINT_URL_METERS}",
            status=404,
            payload=None,
            repeat=True,
        )
    if test_disabled_ct or test_disabled_prod_ct:
        override_mock(
            mock_aioresponse,
            "get",
            f"{full_host}{ENDPOINT_URL_METERS}",
            status=200,
            payload=meter_json,
            repeat=True,
        )
    if test_with_prod_json_fail:
        override_mock(
            mock_aioresponse,
            "get",
            f"{full_host}{URL_PRODUCTION_JSON}",
            status=404,
            payload=None,
            repeat=True,
        )
    if test_disabled_prod_ct:
        override_mock(
            mock_aioresponse,
            "get",
            f"{full_host}{URL_PRODUCTION_JSON}",
            status=200,
            payload=prod_json,
            repeat=True,
        )
    if test_with_prod_fail:
        override_mock(
            mock_aioresponse,
            "get",
            f"{full_host}{URL_PRODUCTION}",
            status=404,
            payload=None,
            repeat=True,
        )
    # enable probe raise if requested for test
    envoy = await get_mock_envoy(
        test_client_session, v2_acb_mode=False, update=False, envoy_options=raise_option
    )

    did_raise = False
    try:
        await envoy.probe()
        data = await envoy.update()
        assert (test_with_prod_json_fail and URL_PRODUCTION_JSON not in data.raw) or (
            not test_with_prod_json_fail and URL_PRODUCTION_JSON in data.raw
        )
        assert (test_with_prod_fail and URL_PRODUCTION not in data.raw) or (
            not test_with_prod_fail and URL_PRODUCTION in data.raw
        )
        assert (test_disabled_prod_ct and URL_PRODUCTION_V1 in data.raw) or (
            not test_disabled_prod_ct and URL_PRODUCTION_V1 not in data.raw
        )

    except EnvoyProbeFailed:
        did_raise = True

    assert (should_raise and did_raise) or (not should_raise and not did_raise)

    assert envoy._supported_features == features
