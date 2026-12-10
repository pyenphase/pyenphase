# Known Issues

For library issues see [pyenphase GitHub](https://github.com/pyenphase/pyenphase/issues).

Various issues with the Envoy data have been reported; these vary by firmware version running in the Envoy. Newer Envoy firmware may resolve these or introduce new issues. Where possible the library will provide work-arounds for these, but there are cases this is not possible.

Available firmware versions differ per region or country. Although sequentially numbered, not all firmware versions are available in each country or region.

Firmware release notes are available from the [Enphase installers resources webpage](https://enphase.com/installers/resources/documentation/communication?&f%5B0%5D=document%3A217). On the page select your country, device and type of document.

## Daily Outage at 11 PM

Each day, shortly after 11 PM local Envoy time, the Envoy performs some internal resets and cleanups. These cause the Envoy to become unresponsive. How long this outage lasts, varies by hardware type and/or firmware version. Some endpoints may reply, others timeout.

Pyenphase uses retries when a request fails. Default retry setup is no more than {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_DELAY` (150) seconds elapsed at the start of a new retry, or no more than {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_ATTEMPTS` (6) attempts. Each try uses the timeout specified in {py:class}`pyenphase.Envoy` or the default {py:attr}`~pyenphase.const.LOCAL_TIMEOUT` (45) seconds value. With the default timeout and settings, this results in upto 3 retries upon timeout or up to 6 attempts if the failures take less time. This also accounts for the random wait time between retries of upto 5 seconds. The overall time before the request returns maybe take up to 195 seconds if the last retry starts right before the 150 second mark.

If this 11 PM outage still results in errors, consider using the {py:meth}`pyenphase.Envoy.set_retry_policy` method to tune a retry scheme that may handle the issue better. One option is to increase the number of attempts and allowed elapsed time. Such setting may solve the issue, but comes with the setback of a long delay before any result is returned. Also be aware that the retry settings apply to each endpoint request. If all requests are slow, overall data collection using {py:meth}`~pyenphase.Envoy.update` may take way longer then the set elapsed time.

An alternative approach is based on the assumption that some endpoints actually reply during the outage period. Setting `continue_update` in {py:meth}`pyenphase.Envoy.set_retry_policy`, together with a lower number of retry attempts will let the {py:meth}`~pyenphase.Envoy.update` method continue getting other endpoints in case of timeouts. It will now use the maximum elapsed time for the whole update {py:meth}`~pyenphase.Envoy.update`. This may result in overall successful data retrieval, but will have `None` or `{}` data for the endpoints that timed-out. The application must be able to handle `None` and `{}` data. This only works for Timeout errors, not for other errors.

```{note}
When using update() as a first discovery call after the Probe call or with Probe called from update(), do not use it with `continue_update` enabled as there is no way to distinguish between unavailable endpoints and endpoints that temporarily timed-out. Both will have `None` or `{}` in their data records.
```

If a probe is performed during the outage, it may not find all endpoints and fallback to alternatives or not provide data for these at all. A repeated probe is needed as soon as the outage is passed.

## 1.2 MWh stepdown in lifetime production as of 8.2.4264

The envoy, as of firmware 8.2.4264, reportedly decreases the Lifetime energy production value by 1.2 MWh at irregular times. The current hypothesis is that the step change occurs when one of the inverters exceeds an internal lifetime joules counter of 32 bit, which is 1.19 MWh, and resets to zero. This leads to a decrease of 1.2 MWh in the aggregated value for all inverters.

This has been reported for Envoy non-metered and Envoy metered without installed CT. It is expected to occur on Envoy metered as well.

## Today and Last 7 day production equal to Lifetime as of 8.3.5528

The envoy, as of 8.3.5528, reports in the /production report todays and Last 7 days energy values with the same values as the lifetime value for both production and consumption. This impacts the reported value for Envoy metered. Envoy not metered or metered without CT are not impacted as these report data from different endpoint data.

(battery-mode-overwritten)=

## Enlighten cloud overwriting locally-set battery mode as of 8.2.4225

The Envoy maintains a persistent outbound connection to the Enlighten cloud service, which periodically uses this connection to push tariff configuration to the gateway. When a local API write via {py:meth}`pyenphase.Envoy.set_storage_mode` sets a mode that differs from the cloud-held configuration, the cloud will typically overwrite it within one to two minutes. The overwrite is identifiable in the tariff response: the `date` field is updated to a timestamp that was not written by the local PUT request, `opt_schedules` is restored to `true`, and the mode reverts to `self-consumption`. Enphase have confirmed this behaviour is intentional.

A similar effect occurs when using {py:meth}`~pyenphase.Envoy.enable_charge_from_grid`, {py:meth}`~pyenphase.Envoy.disable_charge_from_grid` or {py:meth}`~pyenphase.Envoy.set_reserve_soc`. The net effect is that these methods are no longer functional.

Until a resolution is found, you must use the Enphase App to control these features.

## Inverter device data

The [inverter device data](endpoint_json.md#ivppdmdevice_data) includes a `deviceDataLimit` that appears to be fixed at 50. If more inverters are installed, only data for the first `deviceDataLimit` inverters is included, resulting in missing inverter data. When the reported `deviceCount` is greater than or equal to `deviceDataLimit`, {py:class}`inverter data <pyenphase.EnvoyData.inverters>` falls back to [/api/v1/production/inverters](endpoint_json.md#apiv1productioninverters) to avoid data loss; device detail data will then be unavailable for all inverters.

It is reported that the [`/ivp/pdm/device_data` endpoint](./endpoint_json.md#ivppdmdevice_data) may have a missing or empty `lastReading` section for one or more inverter (`pcu`) devices. These inverters are excluded from the {py:class}`inverter data <pyenphase.EnvoyData.inverters>` in the {py:meth}`~pyenphase.Envoy.update` results. When the `lastReading` section is restored in a later collection, the inverter is again included in the results.

If inverters are excluded for any reason, a one-time warning is issued that is repeated when additional inverters are excluded, every 60 update() calls or when a repeated failure occurs after an inverter resumed normal operation. The list of inverters with issues is included in the warning. For more details enable debug. If these warnings are because of configuration changes in the Envoy, like inverters switched off or removed, then probe should be rerun.

(storage-ct-zero-phase_and-agg-drop)=

## Intermittent storage CT zero phase data and aggregate value drop in 8.3.6xxx

First reported for 8.3.6087 and 8.3.6086, assumed in firmware 8.3.6000 and later, a metered Envoy with a storage CT in split mode, two-phase configuration, intermittently reports data of one phase with all zero values and the aggregate values drop to the values of the other phase that still has data, typically 50% of normal value. As a result the aggregate values which are the sum of the 2 phases, switch between the sum of both and the value of the single non-zero phase.

The library detects this issue and returns None instead of the incorrect aggregate and phase storage CT values in {py:attr}`~pyenphase.EnvoyData.ctmeters` and {py:attr}`~pyenphase.EnvoyData.ctmeters_phases`. Be aware that with a broken storage CT, the None value may exist for extended time instead of the intermittent issue.

None has been added to the envoy data model for ctmeters and ctmeters_phases.

## Envoy metered silently falls back to inverter data from /production in 5.3.5528

As of firmware 5.3.5528 (and maybe earlier) metered envoy with production CT installed, intermittently report bogus data in /production type=eim section, recognizable by activeCount: 0.

A silent fallback from production to inverters data section of /production then happens because of the activecount (and potentially other values as well) being 0. The inverter data segment for this and others firmwares has incorrect values that differ from the eim segment. This results in step changes in the value, from the original type=eim values to the wrong type=inverters value and back.

The library detects the situation and will not fallback to the faulty data, instead it will return None in the system_production data record. None will be returned as long as activeCount remains zero. In prior versions (incorrect) data from the /api/v1/production endpoint was returned.

If the Envoy firmware is also [reporting total consumption as net-consumption](#consumption-data-set-to-net-consumption-data-in-835433), consumption data for aggregate and phase data will be reported as None as well. This because no reliable production data is available to apply the needed correction.

## Consumption data set to net consumption data in 8.3.5433

In 8.3.5433 firmware, the production report has (total-)consumption data equal to net-consumption data. This is reported for metered Envoy with TOTAL-CONSUMPTION CT installed. It is not (yet) clear whether this is the case as well for NET-CONSUMPTION CT installations. Pyenphase now checks values of lifetime energy and power of both consumption types and if equal, adds production values to the consumption values to obtain correct data.

For anyone already running 8.3.5433, the consumption total has previously dropped to the net value. Upgrading to this pyenphase version makes it jump back up in a single reading. For example Home Assistant's total_increasing energy statistics interpret a jump as real consumption, so users can see a large one-off spike in their energy dashboard on the update that lands this fix. Nothing in the library can avoid this, this is not another bug, but rather the repair of the issue that came with firmware 8.3.5433.

## Standard Envoy (not-metered) zero data in 8.3.5422

As of 8.3.5422, fixed in 8.3.6022, the Standard Envoy, not-metered type, reports all zeros in its /api/v1/production endpoint. The library detects the situation and switches to using the inverters data section of the /production endpoint. The inverters section is lacking Today and Last 7 days values, these will be set to zero.

## Envoy stalled lifetime production data for metered without installed CT in 8.2.4264

As of 8.2.4264, the Envoy metered without configured CT, reports stalled lifetime production in its /api/v1/production endpoint. The library detects the situation and switches to using the inverters data section of the /production endpoint based on the imeter value in the /info xml, found CT count and the firmware version >= 8.2.4264. If imeter is true, ct count zero and firmware >= 8.2.4264 then a fallback to the inverters section of the /production report will be used. The inverters section is lacking Today and Last 7 days values, these will be set to zero.

## Lifetime production value reset to zero before 8.0.0

The envoy, before firmware 8.0.0, reportedly set the Lifetime energy production value to zero when reaching 1.2 MWh. The current hypothesis is that this occurred because of an internal value overflow.

## Today and Last 7 day value issues before 8.0.0

Older firmware versions before version 8.0 reportedly did not reset todays and last 7 day energy at midnight but at a later time. Also zero data, changes to a lower value, unexpected spikes, and resets to a non-zero value that seems to gradually increase over time have been reported. There is no clear one-to-one relation to firmware versions for these issues.
