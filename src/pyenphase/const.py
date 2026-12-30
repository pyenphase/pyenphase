"""pyenphase constant definitions"""

import enum

import aiohttp
from awesomeversion import AwesomeVersion

# Versions
LEGACY_ENVOY_VERSION = AwesomeVersion("3.9.0")
ENSEMBLE_MIN_VERSION = AwesomeVersion("5.0.0")
AUTH_TOKEN_MIN_VERSION = AwesomeVersion("7.0.0")
METERED_CT_NO_PRODUCTION_FALLBACK = AwesomeVersion("8.0.0")
METERED_NOCT_FALLBACK_TO_INVERTERS = AwesomeVersion("8.2.4264")
PRODUCTION_TOTAL_IS_NET_CONSUMPTION = AwesomeVersion("8.3.5433")
STORAGE_CT_FALLBACK_TO_ONE_CHANNEL = AwesomeVersion("8.3.6000")

# URL constants belong after this point
# Include in docs from here

# System Production
URL_PRODUCTION_INVERTERS = "/api/v1/production/inverters"
URL_DEVICE_DATA = "/ivp/pdm/device_data"
URL_PRODUCTION_V1 = "/api/v1/production"
URL_PRODUCTION_JSON = "/production.json?details=1"
URL_PRODUCTION = "/production"

# Authentication
URL_AUTH_CHECK_JWT = "/auth/check_jwt"

# Battery and Enpower Status
URL_DRY_CONTACT_STATUS = "/ivp/ensemble/dry_contacts"
URL_DRY_CONTACT_SETTINGS = "/ivp/ss/dry_contact_settings"
URL_ENSEMBLE_INVENTORY = "/ivp/ensemble/inventory"
URL_ENSEMBLE_STATUS = "/ivp/ensemble/status"
URL_ENSEMBLE_SECCTRL = "/ivp/ensemble/secctrl"
URL_ENCHARGE_BATTERY = "/ivp/ensemble/power"
URL_GRID_RELAY = "/ivp/ensemble/relay"
URL_POWER_EXPORT = "/ivp/ss/pel_settings"
URL_TARIFF = "/admin/lib/tariff"
URL_ACB_CONFIG = "/admin/lib/acb_config"
# ?deleted=1 requests that the Envoy include decommissioned devices in the response;
# the updater filters these out by checking admin_state != 0.
URL_INVENTORY = "/inventory.json?deleted=1"

#: Ensemble Generator Configuration endpoint for :any:`EnvoyGeneratorUpdater`
URL_GENERATOR = "/ivp/ensemble/generator"
#: Generator Configuration endpoint for :any:`EnvoyGeneratorUpdater`
URL_GEN_CONFIG = "/ivp/ss/gen_config"
#: Generator mode endpoint for :any:`EnvoyGeneratorUpdater`
URL_GEN_MODE = "/ivp/ss/gen_mode"
#: Generator schedule endpoint for :any:`EnvoyGeneratorUpdater`
URL_GEN_SCHEDULE = "/ivp/ss/gen_schedule"

# Meters data
ENDPOINT_URL_METERS = "/ivp/meters"
ENDPOINT_URL_METERS_READINGS = "/ivp/meters/readings"

# Interface configuration
ENDPOINT_URL_HOME = "/home"

# Include in docs to here
# only URL constants belong before this point


#: Valid generator modes for :any:`Envoy.set_generator_mode`
GENERATOR_MODES: frozenset[str] = frozenset({"off", "on", "auto"})

#: Settable generator schedule fields for :any:`Envoy.update_generator_schedule`
GENERATOR_SCHEDULE_SETTINGS: frozenset[str] = frozenset(
    {
        "exercise_freq_in_weeks",
        "exercise_day",
        "exercise_start",
        "exercise_duration",
        "default_start_soc",
        "default_stop_soc",
    }
)

#: Valid exercise days for :any:`Envoy.update_generator_schedule`,
#: in the capitalized short-day-name form the generator firmware reports
GENERATOR_EXERCISE_DAYS: tuple[str, ...] = (
    "Mon",
    "Tue",
    "Wed",
    "Thu",
    "Fri",
    "Sat",
    "Sun",
)

#: List of endpoints reported by :py:meth:`pyenphase.Envoy.fixture_collection`
#: see :ref:`endpoint JSON<endpoint-json>` for endpoint data descriptions.
FIXTURE_LIST = [
    "/info",
    URL_PRODUCTION_V1,
    URL_PRODUCTION_INVERTERS,
    URL_PRODUCTION_JSON,
    URL_PRODUCTION,
    URL_ENCHARGE_BATTERY,
    URL_ENSEMBLE_INVENTORY,
    URL_DRY_CONTACT_STATUS,
    URL_ENSEMBLE_STATUS,
    URL_ENSEMBLE_SECCTRL,
    URL_GRID_RELAY,
    URL_DRY_CONTACT_SETTINGS,
    URL_TARIFF,
    URL_GEN_CONFIG,
    URL_GEN_SCHEDULE,
    URL_GENERATOR,
    URL_GEN_MODE,
    ENDPOINT_URL_METERS,
    ENDPOINT_URL_METERS_READINGS,
    URL_DEVICE_DATA,
    ENDPOINT_URL_HOME,
    URL_INVENTORY,
    URL_ACB_CONFIG,
    # additional not yet used endpoints
    URL_POWER_EXPORT,
    "/ivp/sc/pvlimit",
    "/ivp/sc/sched",
    "/ivp/livedata/status",
    "/ivp/pdm/energy",
]


LOCAL_TIMEOUT = aiohttp.ClientTimeout(
    # The envoy can be slow to respond but fast to connect to we
    # need to set a long timeout for the read and a short timeout
    # for the connect
    total=45.0,
    connect=10.0,
    sock_read=45.0,
)  #: default timeout used for requests

# Requests should no longer retry after max delay (sec) or attempts since first try
# Default is LOCAL_TIMEOUT of 45 sec with some wait time between retries
# which results in retries after 45-90-135-180. max delay of 120 == 3 tries, 150 == 4
DEFAULT_MAX_REQUEST_DELAY = 150  #: default maximum request retry time in seconds
DEFAULT_MAX_REQUEST_ATTEMPTS = 6  #: default maximum request retry attempts
MAX_REQUEST_DELAY = DEFAULT_MAX_REQUEST_DELAY  #: deprecated alias
MAX_REQUEST_ATTEMPTS = DEFAULT_MAX_REQUEST_ATTEMPTS  #: deprecated alias
MAX_PROBE_REQUEST_DELAY = 50  #: maximum elapsed probe retry time in seconds
MAX_PROBE_REQUEST_ATTEMPTS = 4  #: maximum request probe retry attempts


class SupportedFeatures(enum.IntFlag):
    """
    Features available from Envoy

    Each supported feature maps to a specific data set or information
    that can be provided by an Envoy. Depending on actual make, firmware
    and installed components an Envoy may provide 1 or more features.
    All Envoy should at least report solar production, marked as PRODUCTION.

    Class :any:`EnvoyUpdater` updaters will set these features flags
    during the :any:`Envoy.probe` phase. During data collection by
    :any:`Envoy.update` each updater with set features will be used to
    collect the specific data.

    .. code-block:: python

        from pyenphase.const import SupportedFeatures

        # set METERING flag
        features |= SupportedFeatures.METERING

        # test features
        if features.PRODUCTION in supported_features:
            pass

        if features & SupportedFeatures.DUALPHASE:
            pass
    """

    INVERTERS = 1  #: Envoy reports solar panel inverters
    METERING = 2  #: Envoy reports active production meter
    TOTAL_CONSUMPTION = 4  #: Envoy reports total consumption
    NET_CONSUMPTION = 8  #: Envoy reports net consumption
    ENCHARGE = 16  #: Envoy reports encharge data
    ENPOWER = 32  #: Envoy reports Enpower data
    PRODUCTION = 64  #: Envoy reports solar production data
    TARIFF = 128  #: Envoy reports tariff information
    DUALPHASE = 256  #: Envoy metered is configured in split phase mode
    THREEPHASE = 512  #: Envoy metered is configured in three phase mode
    CTMETERS = 1024  #: Envoy has enabled CT meter(s)
    GENERATOR = 2048  #: Envoy reports generator data
    ACB = 4096  #: Envoy reports ACB Battery data
    DETAILED_INVERTERS = 8192  #: Detailed inverter data is reported
    COLLAR = 0x4000  #: Envoy reports a Collar
    C6CC = 0x8000  #: Envoy reports a C6 Combiner controller
    GENERATOR_SCHEDULE = 0x10000  #: Envoy has generator schedule defined


class PhaseNames(enum.StrEnum):
    """Electricity grid phase names."""

    PHASE_1 = "L1"  #: first phase (1, A, ..)
    PHASE_2 = "L2"  #: second phase (2, B, ..)
    PHASE_3 = "L3"  #: third phase (3, C, ..)


#: list to access :any:`PhaseNames` by numerical index.
#:
#: .. code-block:: python
#:
#:     phase_count = 2
#:     for phase in range(phase_count):
#:         print(production[PHASENAMES[phase]])
#:
PHASENAMES: list[str] = list(PhaseNames)

# serials used to anonymize fixture report data
ENVOY_SERIAL = "123456789012"

#: map device names to start of replacement serial number ranges
#: for use in :py:func:`~pyenphase.anonymization.anonymize_serials`
TYPE_SERIALS = {
    "PCU": "100000000001",
    "ACB": "200000000001",
    "ENCHARGE": "300000000001",
    "ENPOWER": "400000000001",
    "COLLAR": "510000000001",
    "C6 COMBINER CONTROLLER": "520000000001",
    "C6 RGM": "530000000001",
    "NSRB": "610000000001",
    "ESUB": "620000000001",
    "ENCH_PCU": "630000000001",
    "ENCH_BMU": "640000000001",
    "UNKNOWN": "990000000001",
}

# for anonymization each value should have entry in type_serials
#: map devtypes to names in :any:`TYPE_SERIALS`
#: for use in :py:func:`~pyenphase.anonymization.anonymize_serials`
DEVICE_TYPES = {
    1: "PCU",
    11: "ACB",
    12: "NSRB",
    13: "ENCHARGE",
    14: "ENCH_PCU",
    16: "ENCH_BMU",
    17: "ENPOWER",
    19: "ESUB",
    20: "ESUB",
    27: "COLLAR",
    115: "C6 RGM",
    125: "C6 COMBINER CONTROLLER",
    0: "UNKNOWN",
}
ANONYMIZATION_EXC = (KeyError, ValueError, IndexError, TypeError, AttributeError)
ANONYMIZATION_ERROR_KEY = "anonymization_errors_log"


class FIXTURE_STATE(enum.Enum):
    """Result of fixture usability check returned by :py:func:`~pyenphase.utilities.usable_fixture`."""

    UNUSABLE = 0  #: Endpoint is present, is of specified type, <endpoint>_log['code'] is present but not 200
    USABLE = 1  #: Endpoint is present, is of specified type, <endpoint>_log['code'] == 200 or not present and defaulted to 200
    TYPE_ERROR = 2  #: Endpoint is present but not of specified type
    MISSING = 3  #: Endpoint is not present


class MASK_STATE(enum.StrEnum):
    """Result of endpoint anonymization returned by :py:func:`~pyenphase.anonymization.anonymize_serials`."""

    UNCHANGED = "unchanged"  #: Endpoint data was not changed by anonymization
    MASKED = (
        "masked"  #: Endpoint data was changed by anonymization and no errors occurred
    )
    FAILED = "failed"  #: Endpoint data was changed by anonymization but errors occurred and change may be incomplete
    REMOVED = "removed"  #: Endpoint is removed from data as failures occurred and strict mode is enabled


class EnvoyOptions(enum.IntFlag):
    """
    Options to enable or disable for Envoy data collection

    EnvoyOptions allow selection of :py:class:`~pyenphase.Envoy`
    non-standard operation or features that are not automatically
    detected and enabled or disabled.

    """

    #: Envoy is not equipped with solar inverters.
    #: This will disable collection of the /production endpoints
    #: as these hang and timeout without inverters installed.
    #: Production is reported from /api/v1/production. Its meaning is unclear.
    #: Consumption data is not reported. Use the CT data instead.
    #: Do NOT enable if ACB batteries are installed as
    #: these report through /production as well
    NO_SOLAR = enum.auto()

    #: As of pyenphase v3, acb data is not included in inverter data as it
    #: is (incorrectly) in v2. This may break applications. Use this mode to
    #: include acb battery data in inverter data. This option is a future
    #: replacement of the v2_acb_mode parameter which will be removed in a
    #: future version. Currently either of the 2 enable methods can be used.
    V2_ACB_MODE = enum.auto()

    #: Enables production updater probe to raise instead of returning `None`
    #: when /production.json?details=1 fails, is_metered is set in /info,
    #: firmware version >= 8.0 and ct are reported or the meter updater failed.
    #: This to avoid fallback to degraded incorrect data if the Envoy is slow
    #: or fails to reply for the endpoints, like during the 11pm outage.
    #: When ENABLE_PRODUCTION_PROBE_RAISE is set, the mechanism will be enabled.
    #: Use it to prevent probe from falling back to other endpoints which leads
    #: to incorrect data for some envoy firmware and configurations. See
    #: :ref:`the 11PM outage issues.<daily-outage-at-11-pm>`
    ENABLE_PRODUCTION_PROBE_RAISE = enum.auto()

class RetryElements(enum.StrEnum):
    """Dict keys for retry policy result."""

    TIMEOUT = "timeout"  #: timeout in effect
    MAX_ATTEMPTS = "max_attempts"  #: maximum attempts for a retry
    MAX_DELAY = "max_delay"  #: maximum elapsed time for retrying
    WAIT_MULTIPLIER = "wait_multiplier"  #: wait multiplier value
    STOP_BEFORE = "stop_before"  #: stop_before is active
    CONTINUE_UPDATE = "continue_update"  #: :py:meth:`pyenphase.Envoy.update` may continue on next on timeout
    LIMIT_UPDATE_TO_DELAY = "limit_update_to_delay"  #: Use max_delay as overall time limit for :py:meth:`pyenphase.Envoy.update` call if continue_update is on

