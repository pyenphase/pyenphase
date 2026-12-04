(endpoint-json)=

# Endpoint JSON

This section describes the Envoy data used by the library.

Enphase's website documents the Envoy local API document [TEB-00060-2.0-EN](https://enphase.com/download/iq-gateway-local-apis-or-ui-access-using-token). Their installer web site also provides access to documentation. As it’s a dynamic resource, use the filters for “Communication Device” and select the Envoy or IQ Gateway types. This [example link](https://enphase.com/installers/resources/documentation/communication) preselects communication documents, but results may have changed already by now. Use the product filters for Envoy or IQ Gateway and the “Design and Tech Briefs” topic filter.

A wealth of information on the Enphase local Envoy api is available from [Matthew1471's github repository](https://github.com/Matthew1471/Enphase-API), which is an excellent resource.

```{note}
The JSON data in this document are intended to explain which data is used and how it is sourced. Each individual JSON example is not related to the others. They may be sourced from same or different devices, different firmware versions, at different moments in time or combined from different sources.
```

The endpoints used by the library are:

```{include} ../src/pyenphase/const.py
:start-after: Include in docs from here
:end-before: Include in docs to here
:literal:
```

(endpoint_info)=

## /info

### description

This endpoint is accessible without token authorization and provides information on system serial-number, part-numbers, running packages, firmware version and build date. It returns an xml formatted data set.

### xml

```{literalinclude} ./json_data/info.xml
:language: xml
```

## /home

### description

This endpoint is accessible without token authorization and provides information on configured network interfaces and communication. It is used to retrieve active network device when using {py:attr}`~pyenphase.Envoy.interface_settings`.

### json

```{literalinclude} ./json_data/home.json
:language: json
```

(endpoint_admin_lib_tariff)=

## /admin/lib/tariff

(endpoint_admin_lib_tariff_description)=

### description

This endpoint provides tariff schedules configured in the Envoy.

(endpoint_admin_lib_tariff_json)=

### json

```{literalinclude} ./json_data/admin_lib_tariff.json
:language: json
```

## /api/v1/production

### description

This endpoint is used for production data of a non‑metered Envoy or a metered Envoy without CTs installed. It only contains aggregated phase data. Data is measured/calculated by the Envoy.

Also see [Known Issues](known_issues.md#production--consumption-data).

### JSON

```{literalinclude} ./json_data/api_v1_production.json
:language: json
```

(endpoint_inverters)=

## /api/v1/production/inverters

### description

This is the endpoint used for basic inverter production data. If the [device_data](#ivppdmdevice_data) endpoint is also available, the latter one will be used for inverter data.

### JSON

```{literalinclude} ./json_data/api_v1_production_inverters.json
:language: json

```

(endpoint_inventory)=

## /inventory.json?deleted=1

(endpoint_inventory_description)=

### description

This endpoint provides details on configured devices used by the Envoy. It is not currently used for data collection, but it is included in {py:meth}`~pyenphase.Envoy.fixture_collection` data for background details.

(endpoint_inventory_json)=

### JSON

```{literalinclude} ./json_data/inventory.json
:language: json

```

(endpoint_ensemble_inventory)=

## /ivp/ensemble/inventory

(endpoint_ensemble_inventory_description)=

### description

This is the endpoint with the inventory of Ensemble devices. Used by the {py:class}`~pyenphase.updaters.ensemble.EnvoyEnembleUpdater` to identify configured `ENPOWER`, `ENCHARGE`, `COLLAR` and `C6 COMBINER CONTROLLER` devices.

(endpoint_ensemble_inventory_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_inventory.json
:language: json

```

(endpoint_ensemble_power)=

## /ivp/ensemble/power

(endpoint_ensemble_power_description)=

### description

This is the endpoint with actual power data of Ensemble batteries.

(endpoint_ensemble_power_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_power.json
:language: json

```

(endpoint_ensemble_secctrl)=

## /ivp/ensemble/secctrl

(endpoint_ensemble_secctrl_description)=

### description

This is the endpoint with Ensemble grid settings and includes some aggregate data of Ensemble devices. The aggregate data is reported in {py:class}`~pyenphase.models.encharge.EnvoyEnchargeAggregate`. (The same data is also reported as a `"secctrl"` entry in [/ivp/ensemble/status](#ivpensemblestatus)).

(endpoint_ensemble_secctrl_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_secctrl.json
:language: json

```

(endpoint_ensemble_dry_contacts)=

## /ivp/ensemble/dry_contacts

(endpoint_ensemble_dry_contacts_description)=

### description

This is the endpoint with the Enpower dry-contacts (relay) status. Used by the {py:class}`~pyenphase.updaters.ensemble.EnvoyEnembleUpdater` to provide dry-contact device data.

(endpoint_ensemble_dry_contacts_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_dry_contacts.json
:language: json

```

(endpoint_ss_dry_contact_settings)=

## /ivp/ss/dry_contact_settings

(endpoint_ss_dry_contact_settings_description)=

### description

This is the endpoint with the Enpower dry-contacts (relay) settings. Used by the {py:class}`~pyenphase.updaters.ensemble.EnvoyEnembleUpdater` to provide dry-contact device settings.

(endpoint_ss_dry_contact_settings_json)=

### JSON

```{literalinclude} ./json_data/ivp_ss_dry_contact_settings.json
:language: json

```

(endpoint_ensemble_status)=

## /ivp/ensemble/status

(endpoint_ensemble_status_description)=

### description

This is the endpoint with the installation status of Ensemble devices. Not currently used for data reporting, but included in the {py:meth}`~pyenphase.Envoy.fixture_collection` data.

(endpoint_ensemble_status_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_status.json
:language: json

```

(endpoint_ensemble_generator)=

## /ivp/ensemble/generator

(endpoint_ensemble_generator_description)=

### description

This is one of the endpoints with the ensemble stand-by generator data. Used by the {py:class}`~pyenphase.updaters.generator.EnvoyGeneratorUpdater`.

(endpoint_ensemble_generator_json)=

### JSON

```{literalinclude} ./json_data/ivp_ensemble_generator.json
:language: json

```

(endpoint_ss_gen_config)=

## /ivp/ss/gen_config

(endpoint_ss_gen_config_description)=

### description

This is the endpoint with the stand-by generator configuration. Used by the {py:class}`~pyenphase.updaters.generator.EnvoyGeneratorUpdater`.

(endpoint_ss_gen_config_json)=

### JSON

```{literalinclude} ./json_data/ivp_ss_gen_config.json
:language: json

```

(endpoint_ss_gen_mode)=

## /ivp/ss/gen_mode

(endpoint_ss_gen_mode_description)=

### description

This is the endpoint with the stand-by generator mode. Used by the {py:class}`~pyenphase.updaters.generator.EnvoyGeneratorUpdater`.

(endpoint_ss_gen_mode_json)=

### JSON

```{literalinclude} ./json_data/ivp_ss_gen_mode.json
:language: json

```

(endpoint_ss_gen_schedule)=

## /ivp/ss/gen_schedule

(endpoint_ss_gen_schedule_description)=

### description

This is the endpoint with the stand-by generator exercise schedule. Used by the {py:class}`~pyenphase.updaters.generator.EnvoyGeneratorUpdater`.

(endpoint_ss_gen_schedule_json)=

### JSON

```{literalinclude} ./json_data/ivp_ss_gen_schedule.json
:language: json

```

## /ivp/meters

### description

This is the endpoint used for installed CT meters configuration.

### JSON

```{literalinclude} ./json_data/ivp_meters.json
:language: json

```

## /ivp/meters/readings

### description

This is the endpoint used for CT meter readings.

### JSON

```{literalinclude} ./json_data/ivp_meters_readings.json
:language: json

```

(endpoint_device_data)=

## /ivp/pdm/device_data

### description

This is the endpoint used for detailed inverter data. If this endpoint is available, it will be used for inverter data instead of the [inverter endpoint](#apiv1productioninverters)

Also see [Known Issues](known_issues.md#inverter-device-data).

### JSON

```{literalinclude} ./json_data/ivp_pdm_device_data.json
:language: json

```

## /production.json?details=1

### description

This is the default endpoint for production and consumption data. It contains data for aggregated and individual phases. Data is measured/calculated by the Envoy. Individual phase data is in the `lines` segment.

- For non-metered Envoy, the `type: "eim"` sections are not present.
- For Envoy-metered without a [_production_ CT](data_ctmeter.md#ct-model):
  - the `production` item where `type == "eim"` and `measurementType == "production"` has `activeCount == 0`.
- For Envoy-metered with:
  - a [_net-consumption_ CT](data_ctmeter.md#ct-model), the _total-consumption_ data is calculated by the Envoy.
  - a [_total-consumption_ CT](data_ctmeter.md#ct-model), the _net-consumption_ data is calculated by the Envoy.
- For Envoy-metered without any _consumption_ CT:
  - the `consumption` item where `type == "eim"` and `measurementType == "net-consumption"` has `activeCount == 0`;
  - the `consumption` item where `type == "eim"` and `measurementType == "total-consumption"` has `activeCount == 0`.

Also see [Known Issues](known_issues.md#production--consumption-data).

### JSON

```{literalinclude} ./json_data/production_details.json
:language: json

```

## /production

### description

This is an endpoint for production and consumption data used when older firmware is running in the Envoy and the [standard endpoint](#productionjsondetails1) is not providing data. It only contains data for aggregated phases, no individual phase data is available. Data is measured/calculated by the Envoy.

- For non-metered Envoy, the `type: "eim"` sections are not present.
- For Envoy-metered without a [_production_ CT](data_ctmeter.md#ct-model):
  - the `production` item where `type == "eim"` and `measurementType == "production"` has `activeCount == 0`.
- For Envoy-metered with:
  - a [_net-consumption_ CT](data_ctmeter.md#ct-model), the _total-consumption_ data is calculated by the Envoy.
  - a [_total-consumption_ CT](data_ctmeter.md#ct-model), the _net-consumption_ data is calculated by the Envoy.
- For Envoy-metered without any _consumption_ CT:
  - the `consumption` item where `type == "eim"` and `measurementType == "net-consumption"` has `activeCount == 0`;
  - the `consumption` item where `type == "eim"` and `measurementType == "total-consumption"` has `activeCount == 0`.

### Known issues

Also see [Known Issues](known_issues.md#production--consumption-data).

### JSON

```{literalinclude} ./json_data/production.json
:language: json

```
