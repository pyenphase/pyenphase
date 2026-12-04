# Tariff data

The tariff data provides information on schedules configured in the Envoy to control battery charge and discharge.

```{Note}
In firmware versions since 8.2.4225, below described methods no longer work. The Enlighten cloud service overwrites a locally-set mode within one to two minutes by pushing its own tariff configuration to the gateway. See [Known Issues](./known_issues.md#enlighten-cloud-overwriting-locally-set-battery-mode-as-of-824225) for details.
```

The Envoy class provides the methods {py:meth}`~pyenphase.Envoy.enable_charge_from_grid`, {py:meth}`~pyenphase.Envoy.disable_charge_from_grid`, {py:meth}`~pyenphase.Envoy.set_reserve_soc` and {py:meth}`~pyenphase.Envoy.set_storage_mode`.

```python
status = await envoy.enable_charge_from_grid()
print(f"{envoy.data.tariff.storage_settings.charge_from_grid}")
print(status)


status = await envoy.disable_charge_from_grid()
print(f"{envoy.data.tariff.storage_settings.charge_from_grid}")
print(status)


value = 25
status = await envoy.set_reserve_soc(value)
print(f"{envoy.data.tariff.storage_settings.reserved_soc}")
print(status)


mode = EnvoyStorageMode.BACKUP
status = await envoy.set_storage_mode(mode, disable_optimized_schedules=True)
print(f"{envoy.data.tariff.storage_settings.mode}")
print(status)
```

On firmware where optimized schedules are supported, passing `disable_optimized_schedules=True` to `set_storage_mode` will also set `opt_schedules` to `False`. When `opt_schedules` is `True`, writes to `storage_settings.mode` are accepted by the gateway and return HTTP 200, but are silently ignored by the battery controller.

## Tariff data source

|                                                                  |                                                        |                                                           |       |
| ---------------------------------------------------------------- | ------------------------------------------------------ | --------------------------------------------------------- | ----- |
| endpoint                                                         | [`/admin/lib/tariff`](endpoint_json.md#adminlibtariff) |                                                           |       |
| json path                                                        | $.tariff                                               |                                                           |       |
|                                                                  |
| {py:class}`class data <pyenphase.EnvoyData.tariff>`              | json node                                              | uom                                                       | Notes |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.currency`         | currency                                               |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.date`             | date                                                   |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.logger`           | logger                                                 |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.seasons`          | seasons                                                |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.seasons_sell`     | seasons_sell                                           |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.single_rate`      | single_rate                                            |                                                           |       |
| {py:attr}`~pyenphase.models.tariff.EnvoyTariff.storage_settings` | storage_settings                                       | {py:class}`~pyenphase.models.tariff.EnvoyStorageSettings` |       |

## Tariff storage settings data source

|                                                                                  |                                                        |                                                       |                                          |
| -------------------------------------------------------------------------------- | ------------------------------------------------------ | ----------------------------------------------------- | ---------------------------------------- |
| endpoint                                                                         | [`/admin/lib/tariff`](endpoint_json.md#adminlibtariff) |                                                       |                                          |
| json path                                                                        | $.tariff.storage_settings                              |                                                       |                                          |
|                                                                                  |
| {py:class}`class data <pyenphase.models.tariff.EnvoyStorageSettings>`            | json node                                              | uom                                                   | Notes                                    |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.charge_from_grid`        | charge_from_grid                                       |                                                       |                                          |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.date`                    | date                                                   |                                                       | Some firmware versions don't return date |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.mode`                    | mode                                                   | {py:class}`~pyenphase.models.tariff.EnvoyStorageMode` |                                          |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.operation_mode_sub_type` | operation_mode_sub_type                                |                                                       |                                          |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.opt_schedules`           | opt_schedules                                          |                                                       | opt_schedules was added in 8.2.42xx      |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.reserved_soc`            | reserved_soc                                           |                                                       |                                          |
| {py:attr}`~pyenphase.models.tariff.EnvoyStorageSettings.very_low_soc`            | very_low_soc                                           |                                                       |                                          |
