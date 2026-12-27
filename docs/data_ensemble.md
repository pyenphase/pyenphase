# Enphase Ensemble

Enphase ensemble [^1] connects the house to the grid, batteries, solar and stand-by generator. With Enpower, it can switch between grid and backup power. It provides information on installed battery storage and power and dry-contacts. The data is provided by the {py:class}`~pyenphase.updaters.ensemble.EnvoyEnembleUpdater` [updater](updaters.md).

[^1]: Older name, more recent name `Enphase Energy System`.

## Ensemble data sources

Ensemble data uses the endpoint [`/ivp/ensemble/inventory`](endpoint_json.md#ivpensembleinventory) as source to identify available components.
Available components are identified by the {py:class}`pyenphase.const.SupportedFeatures` flags {py:attr}`~pyenphase.const.SupportedFeatures.ENPOWER`, {py:attr}`~pyenphase.const.SupportedFeatures.ENCHARGE`, {py:attr}`~pyenphase.const.SupportedFeatures.COLLAR` and {py:attr}`~pyenphase.const.SupportedFeatures.C6CC`. See below for descriptions of these components.

## Enphase Enpower

The Enphase Enpower [^2] connects the home to grid power, the Encharge storage system, solar PV, and stand-by generator. Information on the ENpower device can be obtained from the data available in {py:class}`pyenphase.EnvoyData.enpower` record. It can control dry-contacts (relays) that can be used to control loads based on the state of the grid connectivity.

[^2]: Older Name, more recent name IQ System Controller

The Envoy class provides methods to control grid connectivity and dry-contacts.

```{note}
Use with care and only if fully aware of the impact!
```

- control the grid connection.
  - {py:meth}`~pyenphase.Envoy.go_off_grid`
  - {py:meth}`~pyenphase.Envoy.go_on_grid`

```python
        status = await envoy.go_off_grid()
        if status["mains_admin_state"] != "open":
            #error going off grid


        status = await envoy.go_on_grid()
        if status["mains_admin_state"] != "closed":
            #error going on grid

```

- control the dry contacts.
  - {py:meth}`~pyenphase.Envoy.open_dry_contact`
  - {py:meth}`~pyenphase.Envoy.close_dry_contact`

```python
status = await envoy.close_dry_contact(id)
print(f"{envoy.data.dry_contact_status[id].status}")


status = await envoy.open_dry_contact(id)
print(f"{envoy.data.dry_contact_status[id].status}")
```

- update dry-contact settings.
  - {py:meth}`~pyenphase.Envoy.update_dry_contact`

```{note}
Each call sends all settings of the relay, based on the values from the last envoy.update(). Call envoy.update() before each partial update, or combine the changes for a relay in one call. Otherwise a later update can overwrite an earlier one.
```

```python
new_setting: dict[str, Any] = {}
new_setting["id"] = id
new_setting["load_name"] = load_name

status = await envoy.update_dry_contact(new_setting)
print(status)
```

### Enpower data source

|                                                                            |                                                                    |     |                                      |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------ | --- | ------------------------------------ |
| endpoint                                                                   | [`/ivp/ensemble/inventory`](endpoint_json.md#ivpensembleinventory) |     |                                      |
| json path                                                                  | $[?(@.type=='ENPOWER')].devices[*]                                 |     |                                      |
|                                                                            |
| {py:class}`class data <pyenphase.EnvoyData.enpower>`                       | json node                                                          | uom | Notes                                |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.grid_mode`                | Enpwr_grid_mode                                                    |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.admin_state`              | admin_state                                                        |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.admin_state_str`          | admin_state_str                                                    |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.comm_level_2_4_ghz`       | comm_level_2_4_ghz                                                 |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.comm_level_sub_ghz`       | comm_level_sub_ghz                                                 |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.communicating`            | communicating                                                      |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.firmware_loaded_date`     | img_load_date                                                      |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.firmware_version`         | img_pnum_running                                                   |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.installed_date`           | installed                                                          |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.last_report_date`         | last_rpt_date                                                      |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.mains_admin_state`        | mains_admin_state                                                  |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.mains_oper_state`         | mains_oper_state                                                   |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.operating`                | operating                                                          |     | Firmware 8+ does not have this field |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.part_number`              | part_num                                                           |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.serial_number`            | serial_num                                                         |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.temperature`              | temperature                                                        |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.temperature_unit`         | "F"                                                                |     |                                      |
| {py:attr}`~pyenphase.models.enpower.EnvoyEnpower.zigbee_dongle_fw_version` | zigbee_dongle_fw_version                                           |     | Firmware 8+ does not have this field |

### Dry contacts status data sources

|                                                                        |                                                                          |                                                             |       |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------ | ----------------------------------------------------------- | ----- |
| endpoint                                                               | [`/ivp/ensemble/dry_contacts`](endpoint_json.md#ivpensembledry_contacts) |                                                             |       |
| json path                                                              | $.dry_contacts[*]                                                        |                                                             |       |
|                                                                        |
| {py:class}`class data <pyenphase.EnvoyData.dry_contact_status>`        | json node                                                                | uom                                                         | Notes |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactStatus.id`     | id                                                                       |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactStatus.status` | status                                                                   | {py:class}`~pyenphase.models.dry_contacts.DryContactStatus` |       |

### Dry contact settings data sources

|                                                                                        |                                                                              |                                                             |       |
| -------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ----------------------------------------------------------- | ----- |
| endpoint                                                                               | [`/ivp/ss/dry_contact_settings`](endpoint_json.md#ivpssdry_contact_settings) |                                                             |       |
| json path                                                                              | $.dry_contacts[*]                                                            |                                                             |       |
|                                                                                        |
| {py:class}`class data <pyenphase.EnvoyData.dry_contact_settings>`                      | json node                                                                    | uom                                                         | Notes |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.id`                   | id                                                                           |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.black_start`          | black_s_start                                                                |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.essential_end_time`   | essential_end_time                                                           |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.essential_start_time` | essential_start_time                                                         |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.generator_action`     | gen_action                                                                   | {py:class}`~pyenphase.models.dry_contacts.DryContactAction` |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.grid_action`          | grid_action                                                                  | {py:class}`~pyenphase.models.dry_contacts.DryContactAction` |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.load_name`            | load_name                                                                    |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.manual_override`      | "manual_override" == "true"                                                  |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.micro_grid_action`    | micro_grid_action                                                            | {py:class}`~pyenphase.models.dry_contacts.DryContactAction` |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.mode`                 | mode                                                                         | {py:class}`~pyenphase.models.dry_contacts.DryContactMode`   |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.override`             | "override" == "true"                                                         |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.priority`             | priority                                                                     |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.pv_serial_nb`         | pv_serial_nb                                                                 |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.soc_high`             | soc_high                                                                     |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.soc_low`              | soc_low                                                                      |                                                             |       |
| {py:attr}`~pyenphase.models.dry_contacts.EnvoyDryContactSettings.type`                 | type                                                                         | {py:class}`~pyenphase.models.dry_contacts.DryContactType`   |       |

## Envoy Encharge data

The Enphase Encharge controls battery charge and discharge. Information on it can be obtained from the data available in {py:class}`pyenphase.EnvoyData.encharge_inventory` and {py:class}`pyenphase.EnvoyData.encharge_power` records for individual batteries and {py:class}`pyenphase.EnvoyData.encharge_aggregate` record for all batteries aggregated.

### Encharge inventory data source

|                                                                              |                                                                    |     |                                    |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------ | --- | ---------------------------------- |
| endpoint                                                                     | [`/ivp/ensemble/inventory`](endpoint_json.md#ivpensembleinventory) |     |                                    |
| json path                                                                    | $[?(@.type=='ENCHARGE')].devices[*]                                |     |                                    |
|                                                                              |
| {py:class}`class data <pyenphase.EnvoyData.encharge_inventory>`              | json node                                                          | uom | Notes                              |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.admin_state`              | admin_state                                                        |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.admin_state_str`          | admin_state_str                                                    |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.bmu_firmware_version`     | bmu_fw_version                                                     |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.comm_level_2_4_ghz`       | comm_level_2_4_ghz                                                 |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.comm_level_sub_ghz`       | comm_level_sub_ghz                                                 |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.communicating`            | communicating                                                      |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.dc_switch_off`            | dc_switch_off                                                      |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.encharge_capacity`        | encharge_capacity                                                  |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.encharge_revision`        | encharge_rev                                                       |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.firmware_loaded_date`     | img_load_date                                                      |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.firmware_version`         | img_pnum_running                                                   |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.installed_date`           | installed                                                          |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.last_report_date`         | last_rpt_date                                                      |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.led_status`               | led_status                                                         |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.max_cell_temp`            | maxCellTemp                                                        |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.operating`                | operating                                                          |     | Firmware 8+ does not have this key |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.part_number`              | part_num                                                           |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.percent_full`             | percentFull                                                        |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.serial_number`            | serial_num                                                         |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.temperature`              | temperature                                                        |     |                                    |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.temperature_unit`         | C                                                                  |     |
| {py:attr}`~pyenphase.models.encharge.EnvoyEncharge.zigbee_dongle_fw_version` | zigbee_dongle_fw_version                                           |     | Firmware 8+ does not have this key |

### Encharge power data source

Provides power data for individual batteries.

|                                                                             |                                                            |     |       |
| --------------------------------------------------------------------------- | ---------------------------------------------------------- | --- | ----- |
| endpoint                                                                    | [`/ivp/ensemble/power`](endpoint_json.md#ivpensemblepower) |     |       |
| json path                                                                   | $.devices:[*]                                              |     |       |
|                                                                             |
| {py:class}`class data <pyenphase.EnvoyData.encharge_power>`                 | json node                                                  | uom | Notes |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargePower.apparent_power_mva` | apparent_power_mva                                         |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargePower.real_power_mw`      | real_power_mw                                              |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargePower.soc`                | soc                                                        |     |       |

### Encharge aggregate data source

Aggregated data for batteries, combining older and newer types.

|                                                                                                 |                                                                |     |       |
| ----------------------------------------------------------------------------------------------- | -------------------------------------------------------------- | --- | ----- |
| endpoint                                                                                        | [`/ivp/ensemble/secctrl`](endpoint_json.md#ivpensemblesecctrl) |     |       |
| json path                                                                                       | $                                                              |     |       |
|                                                                                                 |
| {py:class}`class data <pyenphase.EnvoyData.encharge_aggregate>`                                 | json node                                                      | uom | Notes |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.available_energy`                   | ENC_agg_avail_energy                                           |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.backup_reserve`                     | ENC_agg_backup_energy                                          |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.state_of_charge`                    | ENC_agg_soc                                                    |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.reserve_state_of_charge`            | adjusted_backup_soc                                            |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.configured_reserve_state_of_charge` | configured_backup_soc                                          |     |       |
| {py:attr}`~pyenphase.models.encharge.EnvoyEnchargeAggregate.max_available_capacity`             | Enc_max_available_capacity                                     |     |       |

## IQ Metered Collar data

The Enphase IQ Meter Collar is a meter socket adapter with an integrated microgrid interconnection device (MID) and current
sensors for energy consumption metering. The CT sensors in the collar provide the [net-consumption](./data_ctmeter.md#consumption-ct-options) data.

The MID status is available in the {py:class}`pyenphase.EnvoyData.collar` data.

### IQ Metered Collar data source

Provides IQ Meter Collar inventory and MID state data.

|                                                                      |                                                                    |     |       |
| -------------------------------------------------------------------- | ------------------------------------------------------------------ | --- | ----- |
| endpoint                                                             | [`/ivp/ensemble/inventory`](endpoint_json.md#ivpensembleinventory) |     |       |
| json path                                                            | $[?(@.type=='COLLAR')].devices[*]                                  |     |       |
|                                                                      |
| {py:class}`class data <pyenphase.EnvoyData.collar>`                  | json node                                                          | uom | Notes |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.admin_state`          | admin_state                                                        |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.admin_state_str`      | admin_state_str                                                    |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.communicating`        | communicating                                                      |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.firmware_loaded_date` | img_load_date                                                      |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.firmware_version`     | img_pnum_running                                                   |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.installed_date`       | installed                                                          |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.last_report_date`     | last_rpt_date                                                      |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.serial_number`        | serial_num                                                         |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.part_number`          | part_num                                                           |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.temperature`          | temperature                                                        |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.temperature_unit`     | "C"                                                                |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.mid_state`            | mid_state                                                          |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.grid_state`           | grid_state                                                         |     |       |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.control_error`        | control_error                                                      |     |
| {py:attr}`~pyenphase.models.collar.EnvoyCollar.collar_state`         | collar_state                                                       |     |       |

## C6 Combiner data

The C6 Combiner status is available in the {py:attr}`~pyenphase.EnvoyData.c6cc` data.

### C6 Combiner data source

Provides C6 combiner data.

|                                                                        |                                                                    |     |       |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------ | --- | ----- |
| endpoint                                                               | [`/ivp/ensemble/inventory`](endpoint_json.md#ivpensembleinventory) |     |       |
| json path                                                              | $[?(@.type=='C6 COMBINER CONTROLLER')].devices[*]                  |     |       |
|                                                                        |
| {py:class}`class data <pyenphase.EnvoyData.c6cc>`                      | json node                                                          | uom | Notes |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.admin_state`          | admin_state                                                        |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.admin_state_str`      | admin_state_str                                                    |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.communicating`        | communicating                                                      |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.firmware_loaded_date` | img_load_date                                                      |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.firmware_version`     | fw_version                                                         |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.installed_date`       | installed                                                          |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.last_report_date`     | last_rpt_date                                                      |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.serial_number`        | serial_num                                                         |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.part_number`          | part_num                                                           |     |       |
| {py:attr}`~pyenphase.models.c6combiner.EnvoyC6CC.dmir_version`         | dmir_version                                                       |     |       |

## Generator data

Systems with an Enpower and a standby generator installed report generator data. Availability is signaled by the {py:attr}`~pyenphase.const.SupportedFeatures.GENERATOR` and {py:attr}`~pyenphase.const.SupportedFeatures.GENERATOR_SCHEDULE` supported feature flags.

- Generator status (admin, operational relay state, admin mode, schedule state, generator present) is available in {py:attr}`~pyenphase.EnvoyData.generator`, modeled by {py:class}`~pyenphase.models.generator.EnvoyGenerator`.
- Generator configuration (name plate rating, manufacturer, model, start method, warm-up/cool-down minutes) is available in {py:attr}`~pyenphase.EnvoyData.generator_config`, modeled by {py:class}`~pyenphase.models.generator.EnvoyGeneratorConfig`.
- The generator exercise schedule and default state-of-charge settings are available in {py:attr}`~pyenphase.EnvoyData.generator_schedule`, modeled by {py:class}`~pyenphase.models.generator.EnvoyGeneratorSchedule`. The schedule is only available if the {py:attr}`~pyenphase.const.SupportedFeatures.GENERATOR_SCHEDULE` flag is set. If the flag is set, generator_schedule may return None when issues exist with the schedule data.
- The generator operation mode ("off", "on" or "auto") is available in {py:attr}`~pyenphase.EnvoyData.generator_mode`, modeled by {py:class}`~pyenphase.models.generator.EnvoyGeneratorMode`, on firmware exposing the `/ivp/ss/gen_mode` endpoint.

The Envoy class provides the method {py:meth}`~pyenphase.Envoy.set_generator_mode` to control the generator operation mode, {py:meth}`~pyenphase.Envoy.update_generator_schedule` to change the exercise schedule and default state-of-charge settings, and {py:meth}`~pyenphase.Envoy.set_generator_charge_from_generator` to allow or disallow charging batteries from the generator.

```{note}
The generator schedule will only be available when configured in the Envoy using the Enphase tools. If not setup, the {py:attr}`~pyenphase.const.SupportedFeatures.GENERATOR_SCHEDULE` flag will not be set and the {py:attr}`~pyenphase.EnvoyData.generator_schedule` will be `None`. The {py:meth}`~pyenphase.Envoy.update_generator_schedule` can not be used either until a schedule is configured in the Envoy.

Once a schedule is configured in the Envoy, rerun {py:attr}`pyenphase.Envoy.probe` and {py:attr}`pyenphase.Envoy.update` to make the schedule known in the data model. If your application does not specifically use {py:meth}`pyenphase.Envoy.probe` but rather the automatic execution of it by first use of {py:meth}`pyenphase.Envoy.update`, you will need to re-instantiate the Envoy class, which in its simplest form is re-starting your application.
```

{py:meth}`~pyenphase.Envoy.update_generator_schedule` and {py:meth}`~pyenphase.Envoy.set_generator_charge_from_generator` send the whole document to the Envoy, as these endpoints do not support partial updates. The document is built from the data in {py:class}`~pyenphase.EnvoyData`, with only the specified settings changed. ({py:meth}`~pyenphase.Envoy.set_generator_mode` is a single command endpoint and does not work this way.) {py:meth}`~pyenphase.Envoy.update_generator_schedule` takes a dict of settings to change, so a single setting can be changed without specifying the others:

```python
await envoy.update_generator_schedule({"exercise_day": "Sat", "exercise_start": 945})
```

Both return the reply from the Envoy, which is the resulting document. The stored data is updated from it as well, so either can be used to verify what was applied. If the Envoy does not return a complete document, the stored data is left at the last known state instead of an optimistic one and {py:exc}`EnvoyCommunicationError` is raised; the update was sent in that case, so use {py:meth}`~pyenphase.Envoy.update` to establish the actual state.

Both also accept `refresh`, which re-reads the document from the Envoy right before the changes are merged into it:

```python
await envoy.update_generator_schedule({"exercise_day": "Sat"}, refresh=True)
```

Use it when the Enphase cloud or app may have changed settings since the last data collection, so values from stale data are not sent back.

Be aware that when the Envoy returns an incomplete document as a refresh reply, the stored data for the generator_schedule is set to None to reflect the now current state in the Envoy and raises {py:exc}`EnvoyFeatureNotAvailable`.

On systems with Enphase batteries, note that `default_start_soc` and `default_stop_soc` are always part of the schedule document and are applied by the firmware as the active generator start/stop state of charge, as reported in {py:attr}`~pyenphase.EnvoyData.generator`. Values held in {py:attr}`~pyenphase.EnvoyData.generator_schedule` at the time of the call are sent, so if another application changed them since the last data collection, the update will set them back. Use `refresh=True`, call {py:meth}`~pyenphase.Envoy.update` first, or include the wanted SOC values in the settings to change. The generator starts at `default_start_soc` and stops at `default_stop_soc`, so the start value must be lower than the stop value; the resulting pair is validated against the stored values for whichever of the two is not being changed.

On systems without Enphase batteries the Envoy accepts a `charge_from_generator` write with HTTP 200 but normalizes the value back to `true`; do not assume `false` persisted. The returned document and the updated {py:attr}`~pyenphase.EnvoyData.generator_config` report the effective value.

```python
if envoy.data.generator:
    print(f"Generator relay: {envoy.data.generator.oper_state}")

if envoy.data.generator_mode:
    print(f"Generator mode: {envoy.data.generator_mode.gen_cmd}")

    # switch the generator to auto (start on grid loss)
    await envoy.set_generator_mode("auto")

if envoy.data.generator_config:
    print(
        f"Generator: {envoy.data.generator_config.manufacturer} {envoy.data.generator_config.model}"
    )

if schedule := envoy.data.generator_schedule:
    print(
        f"Exercise: every {schedule.exercise_freq_in_weeks} week(s) on "
        f"{schedule.exercise_day} at minute {schedule.exercise_start} "
        f"for {schedule.exercise_duration} minutes"
    )
```

### Generator data source

|                                                                   |                                                                    |     |       |
| ----------------------------------------------------------------- | ------------------------------------------------------------------ | --- | ----- |
| endpoint                                                          | [`/ivp/ensemble/generator`](endpoint_json.md#ivpensemblegenerator) |     |       |
| json path                                                         | $                                                                  |     |       |
|                                                                   |
| {py:class}`class data <pyenphase.EnvoyData.generator>`            | json node                                                          | uom | Notes |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.admin_state` | admin_state                                                        |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.oper_state`  | oper_state                                                         |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.admin_mode`  | admin_mode                                                         |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.schedule`    | schedule                                                           |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.start_soc`   | start_soc                                                          |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.stop_soc`    | stop_soc                                                           |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.exc_on`      | exc_on                                                             |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.present`     | present                                                            |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGenerator.type`        | type                                                               |     |       |

### Generator config data source

|                                                                                     |                                                          |     |       |
| ----------------------------------------------------------------------------------- | -------------------------------------------------------- | --- | ----- |
| endpoint                                                                            | [`/ivp/ss/gen_config`](endpoint_json.md#ivpssgen_config) |     |       |
| json path                                                                           | $                                                        |     |       |
|                                                                                     |
| {py:class}`class data <pyenphase.EnvoyData.generator_config>`                       | json node                                                | uom | Notes |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.max_cont_gen_amps`       | max_cont_gen_amps                                        |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.min_gen_loading_perc`    | min_gen_loading_perc                                     |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.max_gen_efficiency_perc` | max_gen_efficiency_perc                                  |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.name_plate_rating_wat`   | name_plate_rating_wat                                    |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.start_method`            | start_method                                             |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.warm_up_mins`            | warm_up_mins                                             |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.cool_down_mins`          | cool_down_mins                                           |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.gen_type`                | gen_type                                                 |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.model`                   | model                                                    |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.manufacturer`            | manufacturer                                             |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.last_updated_by`         | last_updated_by                                          |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.generator_id`            | generator_id                                             |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorConfig.charge_from_generator`   | charge_from_generator                                    |     |       |

### Generator mode data source

|                                                                           |                                                      |     |       |
| ------------------------------------------------------------------------- | ---------------------------------------------------- | --- | ----- |
| endpoint                                                                  | [`/ivp/ss/gen_mode`](endpoint_json.md#ivpssgen_mode) |     |       |
| json path                                                                 | $                                                    |     |       |
|                                                                           |
| {py:class}`class data <pyenphase.EnvoyData.generator_mode>`               | json node                                            | uom | Notes |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorMode.gen_cmd`         | gen_cmd                                              |     |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorMode.last_updated_by` | last_updated_by                                      |     |       |

### Generator schedule data source

|                                                                                      |                                                              |                        |       |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------ | ---------------------- | ----- |
| endpoint                                                                             | [`/ivp/ss/gen_schedule`](endpoint_json.md#ivpssgen_schedule) |                        |       |
| json path                                                                            | $                                                            |                        |       |
|                                                                                      |
| {py:class}`class data <pyenphase.EnvoyData.generator_schedule>`                      | json node                                                    | uom                    | Notes |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.exercise_freq_in_weeks` | exercise_config.freq_in_weeks                                |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.exercise_start`         | exercise_config.start                                        | minutes since midnight |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.exercise_duration`      | exercise_config.duration                                     |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.exercise_day`           | exercise_config.day                                          |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.default_start_soc`      | default_soc.start_soc                                        |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.default_stop_soc`       | default_soc.stop_soc                                         |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.last_updated_by`        | last_updated_by                                              |                        |       |
| {py:attr}`~pyenphase.models.generator.EnvoyGeneratorSchedule.schedule`               | schedule                                                     |                        |       |

## Enphase AC Battery (ACB) data

Both ACB aggregate and per-device battery data are exposed:

- Aggregate ACB power and SOC are available in {py:attr}`~pyenphase.EnvoyData.acb_power`, modeled by {py:class}`~pyenphase.models.acb.EnvoyACBPower`. ACB_Power may be `None`, when the ACB batteries lose power. This will recover if ACB support was active when this happened. When probe is run during this situation, then ACB support will not be enabled and a new Probe is needed when the batteries are operational again.
- Combined Encharge + ACB SOC/capacity is available in {py:attr}`~pyenphase.EnvoyData.battery_aggregate`, modeled by {py:class}`~pyenphase.models.acb.EnvoyBatteryAggregate`.
- Per-device ACB data is available in {py:attr}`~pyenphase.EnvoyData.acb_inventory`, keyed by serial number and modeled by {py:class}`~pyenphase.models.acb.EnvoyACB`.
- The number of ACB batteries reported in production storage can be read from {py:attr}`~pyenphase.Envoy.acb_count`.

Per-device ACB fields include state and sensor values such as `sleep_enabled`, `sleep_state`, `sleep_min_soc`, `sleep_max_soc`, `percent_full`, `charge_status`, `communicating`, `operating`, `producing`, `last_report_watts`, `max_report_watts`, and `last_report_date`.

```python
print(f"ACB count: {envoy.acb_count}")

if envoy.data.acb_inventory:
    for serial, acb in envoy.data.acb_inventory.items():
        print(serial, acb.sleep_state, acb.percent_full, acb.last_report_watts)
```

ACB sleep control is available with {py:meth}`~pyenphase.Envoy.set_acb_sleep` and {py:meth}`~pyenphase.Envoy.clear_acb_sleep`.

When using `sleep_min_soc` and `sleep_max_soc`, the battery will charge or discharge to reach the configured target boundary before entering sleep mode. For example, if current SOC is above `sleep_max_soc`, it will discharge down to that level, and if SOC is below `sleep_min_soc`, it will charge up to that level.

ACB per-device telemetry from `/inventory` is relatively slow-moving on some systems (observed around 10-15 minutes). This is generally fine for metadata and control-state tracking, but fields like `sleep_enabled`, `percent_full`, and `charge_status` may lag by one reporting interval.

```python
await envoy.set_acb_sleep(
    [
        {
            "serial_num": "122000000001",
            "sleep_min_soc": 10,
            "sleep_max_soc": 20,
        }
    ]
)

await envoy.clear_acb_sleep(["122000000001"])
```

Both ACB control methods require ACB support on the gateway and validate inputs before sending requests.

### AC Battery power data source

|                                                                |                                                                         |     |       |
| -------------------------------------------------------------- | ----------------------------------------------------------------------- | --- | ----- |
| endpoint                                                       | [`/production.json?details=1`](endpoint_json.md#productionjsondetails1) |     |       |
| json path                                                      | $.storage[?(@.type=='acb' && @.activeCount > 0)]                        |     |       |
|                                                                |
| {py:class}`class data <pyenphase.EnvoyData.acb_power>`         | json node                                                               | uom | Notes |
| {py:attr}`~pyenphase.models.acb.EnvoyACBPower.power`           | wNow                                                                    |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyACBPower.charge_wh`       | whNow                                                                   |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyACBPower.state_of_charge` | percentFull                                                             |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyACBPower.state`           | state                                                                   |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyACBPower.batteries`       | activeCount                                                             |     |       |

### AC Battery aggregate data source

|                                                                               |                                                                |     |       |
| ----------------------------------------------------------------------------- | -------------------------------------------------------------- | --- | ----- |
| endpoint                                                                      | [`/ivp/ensemble/secctrl`](endpoint_json.md#ivpensemblesecctrl) |     |       |
| json path                                                                     | $                                                              |     |       |
|                                                                               |
| {py:class}`class data <pyenphase.EnvoyData.battery_aggregate>`                | json node                                                      | uom | Notes |
| {py:attr}`~pyenphase.models.acb.EnvoyBatteryAggregate.available_energy`       | ENC_agg_avail_energy + ACB_agg_energy                          |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyBatteryAggregate.max_available_capacity` | Max_energy                                                     |     |       |
| {py:attr}`~pyenphase.models.acb.EnvoyBatteryAggregate.state_of_charge`        | agg_soc                                                        |     |       |

### AC Battery data source

|                                                             |                                                                                                                                                    |                                                   |                    |
| ----------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------- | ------------------ |
| endpoint                                                    | [`/inventory.json?deleted=1`](endpoint_json.md#endpoint_inventory) and [`/api/v1/production/inverters`](endpoint_json.md#apiv1productioninverters) |                                                   |                    |
| json path                                                   | $[?(@.type=='ACB')].devices[*] and $[?(@.devType==11)]                                                                                             |                                                   |                    |
|                                                             |
| {py:class}`class data <pyenphase.EnvoyData.acb_inventory>`  | json node                                                                                                                                          | uom                                               | Notes              |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.serial_num`        | serial_num                                                                                                                                         |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.part_num`          | part_num                                                                                                                                           |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.sleep_enabled`     | sleep_enabled                                                                                                                                      |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.charge_status`     | charge_status                                                                                                                                      | {py:class}`~pyenphase.models.acb.ACBChargeStatus` |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.device_status`     | device_status                                                                                                                                      |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.percent_full`      | percentFull                                                                                                                                        |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.max_cell_temp`     | maxCellTemp                                                                                                                                        |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.communicating`     | communicating                                                                                                                                      |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.operating`         | operating                                                                                                                                          |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.producing`         | producing                                                                                                                                          |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.sleep_min_soc`     | sleep_min_soc                                                                                                                                      |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.sleep_max_soc`     | sleep_max_soc                                                                                                                                      |                                                   |                    |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.last_report_date`  | lastReportDate                                                                                                                                     |                                                   | from inverter data |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.last_report_watts` | lastReportWatts                                                                                                                                    |                                                   | from inverter data |
| {py:attr}`~pyenphase.models.acb.EnvoyACB.max_report_watts`  | maxReportWatts                                                                                                                                     |                                                   | from inverter data |
