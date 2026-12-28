# Phase data

For a metered Envoy with installed and configured current transformers (CT meters), data for individual phases is reported for solar production in {py:attr}`~pyenphase.EnvoyData.system_production_phases` and house consumption in {py:attr}`~pyenphase.EnvoyData.system_consumption_phases`.

Upon completion of the [probe](usage_intro.md#data-collection) call, the phase setup is available. The {py:attr}`~pyenphase.Envoy.phase_count`, {py:attr}`~pyenphase.Envoy.ct_meter_count`, {py:attr}`~pyenphase.Envoy.phase_mode`, and {py:attr}`~pyenphase.Envoy.consumption_meter_type` are available from the Envoy model.

Phase data is reported for the configured number of phases. Even for single phase systems, the single phase values are available. Reason is that some aggregate values are the sum of their phase values. For non-installed CT, noise may be picked up and added to the aggregate sum value. [CT Voltage](./known_issues.md#incorrect-ct-voltage) is an example showing this behavior.

Phase names are enumerated as `L1`, `L2`, and `L3` by {py:class}`pyenphase.const.PhaseNames`. Phase modes are enumerated as `single`, `split`, and `three` by {py:class}`~pyenphase.models.meters.EnvoyPhaseMode`. CT meter types are enumerated by {py:class}`~pyenphase.models.meters.CtType`. Most common are `production`, `net-consumption`, `total-consumption` and `storage`, but more types exist.

Be aware that `phase_count` and `phase_mode` apply for all configured CTs. Data for non-existing phases in {py:attr}`~pyenphase.EnvoyData.system_production_phases`, {py:attr}`~pyenphase.EnvoyData.system_consumption_phases` and {py:attr}`~pyenphase.EnvoyData.ctmeters_phases` will be `None`. Also, {py:attr}`~pyenphase.EnvoyData.ctmeters_phases` has no entries for unused CT types, so read it for example with `ctmeters_phases.get(CtType.STORAGE)`.

The Envoy property {py:attr}`pyenphase.Envoy.active_phase_count` returns how many phases report non-zero data in the production/consumption reports. This number may be incorrect in some firmware versions.

```python
from pyenphase import Envoy

envoy = Envoy(host_ip_or_name)
await envoy.setup()
print(f"Envoy {envoy.host} running {envoy.firmware}, sn: {envoy.serial_number}")

await envoy.authenticate(username=username, password=password, token=token)

await envoy.probe()

print(f"Number of configured Phases: {envoy.phase_count}")
print(f"Number of configured CT meters: {envoy.ct_meter_count}")
print(f"Phases are configured in: {envoy.phase_mode} mode")
print(f"Phases reported in production/consumption: {envoy.active_phase_count}")
```
