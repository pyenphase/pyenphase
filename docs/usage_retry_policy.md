(retry_policies_doc)=

# Retry policies

(retry_mechanisms_doc)=

## Retry mechanism

The pyenphase {py:meth}`~pyenphase.Envoy.request` method will retry data requests that raise TimeoutError or aiohttp.ClientError errors [^tenacity]. Any other error will be raised and not retried.

[^tenacity]: Pyenphase use the [tenacity](https://tenacity.readthedocs.io/en/latest/) library to implement retry.

To decide if requests raising these errors should be retried, 2 thresholds are available:

- Number of request done, in here commonly referred to as max_attempts.
- Time in seconds elapsed since the start of the first request, in here commonly referred to as max_delay.

Upon a failed request both thresholds are checked. If either one is exceeded, the error is reraised.

### Wait time

If a retry is attempted, it is delayed by some random wait time between 0 and 5 seconds, before the request is started again.

The wait policy used is the random exponential one, it generates a random number between 0 and an increasing upper limit. This results in potential larger random values as retries continue. The control for it is the `wait_multiplier`. The upper limited is calculated at each retry using `min(wait_multiplier * (2 ^ (attempt_number - 1)),5)`. The upper limit starts with `wait_multiplier` value and is capped to the value 5.

The default `wait_multiplier` value is:

```{literalinclude} ../src/pyenphase/envoy.py
:start-at: self._request_wait_multiplier: float
:end-at: self._request_wait_multiplier: float
```

and can be set with the `wait_multiplier` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`. A `wait_multiplier` value of 0 disables wait time before a retry is started.

(max_attempts_doc)=

### Max_attempts

This specifies the maximum attempts that can be done. Default value is {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_ATTEMPTS`. The value can be changed using the `max_attempts` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

```{literalinclude} ../src/pyenphase/const.py
:start-at: DEFAULT_MAX_REQUEST_ATTEMPTS
:end-at: DEFAULT_MAX_REQUEST_ATTEMPTS
```

The threshold check compares the number of attempts done with max_attempts value. If max_attempts is reached, retrying is aborted and the cause error is reraised.

(max_delay_doc)=

### Max_delay

This specifies the time span in which a new retry may be started. Default value is {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_DELAY`. The value can be changed using the `max_delay` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

```{literalinclude} ../src/pyenphase/const.py
:start-at: DEFAULT_MAX_REQUEST_DELAY
:end-at: DEFAULT_MAX_REQUEST_DELAY
```

The threshold check compares the elapsed time in seconds since the start of the first request with the max_delay value. If max_delay is reached or exceeded, no more attempts are allowed, retrying is aborted and the cause error is reraised.

The threshold check is executed when a request attempt fails. By default the check does not account for the random wait time of up to 5 seconds before the next request is started. This may cause the next attempt to actually start after the max_delay time span already expired. In a worst case scenario the request could take a total of `max_delay + 5 + Timeout` seconds before it finally times out.

To constrain the time within which an attempt actually starts to the max_delay value, let the threshold check account for the random wait time. Do this by enabling the `stop_before` option using {py:meth}`~pyenphase.Envoy.set_retry_policy`. When `stop_before` is True, the threshold check will abort if the inserted wait time would cause the max_delay to be exceeded. This will assure no next request is started after the max_delay time. But the last attempt still may be started right before the max_delay en worst case scenario is now `max_delay + Timeout`.

(timeout_doc)=

## Timeout

All requests [^requests] of any method issuing a GET, PUT or POST use a timeout setting. If the request takes more time then the Timeout setting, a time out is raised. The Timeout value is the default timeout value specified in {py:attr}`~pyenphase.const.LOCAL_TIMEOUT`, the timeout specified at {py:class}`~pyenphase.Envoy` instantiation or the value set by using the `timeout` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

[^requests]: Note that requests here are the actual requests send by the internal `_request` method and not the public {py:meth}`~pyenphase.Envoy.update` method. The retry policies are implemented in the {py:meth}`~pyenphase.Envoy.request` method, which update() uses, not in the internal `_request` method. The Timeout setting applies to all requests issued by the internal `_request` method.

Changing this parameter affects all communication with the Envoy.

```{literalinclude} ../src/pyenphase/const.py
:start-at: LOCAL_TIMEOUT
:end-at: )
```

(request_retry_policies_doc)=

## Request retry policy

The {py:meth}`~pyenphase.Envoy.request` method default retry setup is a mix of multiple retries for quick failures, a Timeout that has shown to be effective for most Envoy types and configurations and a max_delay for most cases. On average it will use 3 retries on time outs which is 4 attempts in total. The overall time to completely time out is upto `max_delay + 5 + Timeout` seconds worst case, if the last retry starts right before the `max_delay` expiry mark.

These settings apply to each {py:meth}`~pyenphase.Envoy.request` call. Each one starts fresh with the settings. Tuning settings can be done through the use of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

- If an endpoint never replies within the [timeout](#timeout_doc), consider increasing the timeout value.
- If an endpoint does not time out at moments but not always, like during the [11pm timeout](./known_issues.md#daily-outage-at-11-pm), consider increasing the [max_delay](#max_delay) and a matching [max_attempts](#max_attempts) to allow for more and longer retrying.
- If overall time to time out exceeds your needs and {py:meth}`~pyenphase.Envoy.request` raising TimeoutError is less of an issue, consider lowering [max_attempts](#max_attempts), [max_delay](#max_delay) and / or [timeout](#timeout_doc).

The first 2 options may lead to a longer time for the {py:meth}`~pyenphase.Envoy.request` call to completely time out. The third one may result is missed data more often. Be aware changing timeout will affect all type of requests [^requests].

(authentication_retry_policies_doc)=

## Authentication retry policy

Requests made for token authentication, to the Enlighten cloud to obtain a token and to the Envoy to verify it, are retried on aiohttp.ClientError. Each request is tried up to {py:attr}`~pyenphase.const.MAX_PROBE_REQUEST_ATTEMPTS` times, and no new retry is started once {py:attr}`~pyenphase.const.MAX_PROBE_REQUEST_DELAY` seconds have elapsed. These limits are not changed by {py:meth}`~pyenphase.Envoy.set_retry_policy`.

If the connection still fails, {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` is raised. {py:class}`~pyenphase.exceptions.EnvoyAuthenticationError` is raised when the Envoy or Enlighten did reply, but authentication failed. A TimeoutError because the total time for a single request expired is not retried and raised as is.

(update_retry_policies_doc)=

## Update retry policy

The {py:meth}`~pyenphase.Envoy.update` method refreshes all data through the sequential activation of multiple [updaters](./updaters.md#updaters). Each updater collects a subset of data and may issue one or more {py:meth}`~pyenphase.Envoy.request` method calls. How many updaters are activated depends on the actual Envoy configuration and is determined by the {py:meth}`~pyenphase.Envoy.probe` method. Each {py:meth}`~pyenphase.Envoy.request` method call issued by the updaters use the retry settings as described [above](#retry-mechanism). The {py:meth}`~pyenphase.Envoy.update` method can specify one time overrides for a number of the retry policy settings described above. These overrides are only used by the single update call specifying them.

In the default setup, if any of the updaters requests raises a retried TimeoutError or aiohttp.ClientError error, the {py:meth}`~pyenphase.Envoy.update` method will abort and reraise these as {py:class}`~pyenphase.exceptions.EnvoyCommunicationError`. Any other error raises as is.

When observing {py:meth}`~pyenphase.Envoy.update` failing with {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` some tuning can be considered as described in [request policy](#request-retry-policy). Tuning will be in effect for each individual {py:meth}`~pyenphase.Envoy.request` call.

### Continue update

An alternative approach to ending {py:meth}`~pyenphase.Envoy.update` at first time out, is based on the assumption that some endpoints requested may fail while others are successful. In the default setting this fails the overall call, while data that could be collected may be of value. Using such a continuation obviously leads to a data set with missing data. As the individual updaters first collect all their data before processing it, data per updater is present or missing, not somewhere half-way updated.

Optionally, {py:meth}`~pyenphase.Envoy.update` can be used in a `continue_update` mode. In this mode {py:meth}`~pyenphase.Envoy.update` will continue with a next updater if one times out. This will still be raised as an error, as there will be data with `None` or `{}` values for the endpoints that timed-out, but the partial data can be retrieved by an error handler and used by the application, provided it is capable of handling the missing data.

This may lead to elongated execution time for the {py:meth}`~pyenphase.Envoy.update` call. Each data request issued by the updaters may take up to `max_delay + 5 + Timeout` seconds worst case, if not constrained by the allowed [max_attempts](#max_attempts) setting. If only 1 endpoint fails it is comparable to the default mode, but if multiple endpoints time out, the overall time needed may be significant.

To constrain the overall time needed to a maximum when in `continue_update` mode, the `limit_update_to_delay` flag can be used. The flag is only effective in `continue_update` mode and can be set using the `limit_update_to_delay` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`. With the flag enabled, {py:meth}`~pyenphase.Envoy.update` will continue with a next updater if one times out. But only as long as the elapsed time since the start of the {py:meth}`~pyenphase.Envoy.update` call and the moment at which a next updater or updater request is started does not exceed [max_delay](#max_delay) seconds. See [Wait time](#wait-time) for details how random waits can be controlled.

In `continue_update` mode, with or without the `limit_update_to_delay` flag enabled, no {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` is raised for time outs, unless all endpoints timed out. Instead, {py:class}`~pyenphase.exceptions.EnvoyPartialUpdate` is raised if one or more updaters timed out. Make sure to catch {py:class}`~pyenphase.exceptions.EnvoyPartialUpdate` before its parent classes {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` and {py:class}`~pyenphase.exceptions.EnvoyError`. When raised, no data is returned for the call result and the internal Envoy.data is not updated. The partial data is available in the {py:attr}`~pyenphase.exceptions.EnvoyPartialUpdate.partial_data` field of the error. The {py:attr}`~pyenphase.exceptions.EnvoyPartialUpdate.result` field of the error contains the last update result from {py:meth}`~pyenphase.Envoy.last_update_result`.

Using this mode with a lower number of attempts will let the {py:meth}`~pyenphase.Envoy.update` method continue getting other endpoints in case of timeouts. This may result in overall improved data availability, but requires error handling logic to the data effectively as it is raised as an error because of the missing data.

```python
partial_update: bool = False
try:
    data = await envoy.update()
except EnvoyPartialUpdate as err:
    # catch EnvoyPartialUpdate first
    update_status = err.result
    partial_data = err.partial_data
    partial_update = True
except EnvoyCommunicationError:
    # disaster strikes
    pass
except EnvoyError as err:
    # generic last catch
    pass
if partial_update:
    # evaluate if partial data can be used
    # app must handle None and {} data
    print(f"Success: {update_status.get('success')}")
    print(f"Partial: {update_status.get('partial')}")
    print(f"Partial error: {update_status.get('error')}")
    print(f"Partial coverage: {update_status['coverage']}")

    for updater, status in update_status["updaters"].items():
        print(f"{updater} status: {status['status']}")
        print(f"{updater} log: {status['log']}")
        print(f"{updater} error: {status.get('error')}")
    data = partial_data
```

When {py:class}`~pyenphase.exceptions.EnvoyPartialUpdate` is raised, `Envoy.data` is not updated. `Envoy.data` now contains older data as the data returned in the {py:attr}`~pyenphase.exceptions.EnvoyPartialUpdate.partial_data` error field. Depending on the need, Envoy.data can be replaced by the partial data or the partial data can be used to update Envoy.data from valid data only. In the first case Envoy.data would then again represents the last update results including all None and {} data of the failed records.

```python
if partial_update:
    # replace Envoy data with all partial data from error
    envoy.data = partial_data
```

In the second case, only valid, not None or {}, data from the partial data is used to update Envoy.data and it now holds last known values, but of different collection times.
There also may be data purposely set to None or {} to signal specific situations. This data is excluded from the merge and its purpose is missed. On the other hand, those updates would have been missed equally if the whole dataset is rejected based on the time out. To update Envoy.data with the partial_data, use the {py:meth}`~pyenphase.Envoy.merge_data` method passing it the `partial_data`.

```python
if partial_update:
    #  Envoy data with valid partial data from error
    envoy.merge_data(partial_data)
```

```{note}
When using update() as a first discovery call after the Probe call or with Probe called from update(), do not use it with `continue_update` enabled as there is no way to distinguish between unavailable endpoints and endpoints that temporarily timed-out. Both will have `None` or `{}` in their data records.

Also be aware that the time needed for a Probe call from update() is not included in the timeout guards. Probe will continue with next updaters on timeout, to identify all available endpoints. Its run may far exceed settings for update.
```

### Diagnostics

To analyze failing updates, the {py:attr}`~pyenphase.Envoy.diagnostics` property is available. For the last 60 {py:meth}`~pyenphase.Envoy.update` calls, the results provided by {py:meth}`~pyenphase.Envoy.last_update_result` are kept. The results of the last 120 failed calls are also kept separately. This data allows for limited after the fact analysis without enabling debug.
