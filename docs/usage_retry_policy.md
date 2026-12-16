(retry_policies_doc)=

# Retry policies

(retry_mechanisms_doc)=

## Retry mechanism

Pyenphase {py:meth}`~pyenphase.Envoy.request` method will retry data requests that raise TimeoutError or aiohttp.ClientError errors [^tenacity]. Any other error will be raised and not retried.

[^tenacity]: Refer to the [tenacity](https://tenacity.readthedocs.io/en/latest/) library.

To decide if requests raising these errors should be retried, 2 thresholds are available:

- Number of request retries done, in here commonly referred to as max_attempts.
- Time in seconds elapsed since the start of the first request, in here commonly referred to as max_delay.

Upon a failed request both thresholds are checked. If either one is exceeded, the error is reraised.

### Wait time

If a retry is attempted, it is delayed by some random wait time before it is started. The wait time is a random value between 0 and an upper limit, calculated using `min(wait_multiplier * (2 ^ (attempt_number - 1)),5)`. The upper limit starts with `wait_multiplier` value and increases with each try until reaching 5, possible creating larger random numbers with growing number of attempts.

The default `wait_multiplier` value is:

```{literalinclude} ../src/pyenphase/envoy.py
:start-at: self._request_wait_multiplier: float
:end-at: self._request_wait_multiplier: float
```

and can be set with the `wait_multplyer` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`. A `wait_multyplyer` value of 0 disables wait time before a retry is started.

(max_attempts_doc)=

### Max_attempts

This specifies the maximum amount of retries that can be done. Default value is {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_ATTEMPTS`. The value can be changed using the `max_attempts` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

```{literalinclude} ../src/pyenphase/const.py
:start-at: DEFAULT_MAX_REQUEST_ATTEMPTS
:end-at: DEFAULT_MAX_REQUEST_ATTEMPTS
```

The threshold check compares the number of retries done with max_attempts value. If max_attemps is reached, retrying is aborted and the cause error is reraised.

(max_delay_doc)=

### Max_delay

This specifies the time span in which a new retry may be started. Default value is {py:attr}`~pyenphase.const.DEFAULT_MAX_REQUEST_DELAY`. The value can be changed using the `max_delay` parameter of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

```{literalinclude} ../src/pyenphase/const.py
:start-at: DEFAULT_MAX_REQUEST_DELAY
:end-at: DEFAULT_MAX_REQUEST_DELAY
```

The threshold check compares the elapsed time in seconds since the start of the first request with the max_delay value. If max_delay is reached or exceeded, retrying is aborted and the cause error is reraised.

The threshold check is executed when a retry attempt fails. By default the check does not account for the random wait time of up to 5 seconds before the next request is started. This may cause the next attempt to actually start after the max_delay time span already expired. In a worst case scenario the request could take a total of `max_delay + 5 + Timeout` seconds before it finally times out.

To constrain the time used for the request to the max_delay value, let the threshold check account for the random wait time by enabling the `stop_before` option using {py:meth}`~pyenphase.Envoy.set_retry_policy`. When `stop_before` is True, the threshold check will abort if the inserted wait time would cause the max_delay to be exceeded. This will assure the request takes no longer then max_dealy time.

(timeout_doc)=

## Timeout

All requests [^requests] of any method issuing a GET or POST use a timeout setting. If the request takes more time then the Timeout setting, a time out is raised. The Timeout value is the default timeout value specified in {py:attr}`~pyenphase.const.LOCAL_TIMEOUT`, the timeout specified at {py:class}`~pyenphase.Envoy` instantiation or the value set by using the `timeout` parameter {py:meth}`~pyenphase.Envoy.set_retry_policy`.

[^requests]: Note that requests here are the actual requests send by the internal `_request` method and not the public {py:meth}`~pyenphase.Envoy.update` method. The retry policies are implemented in the {py:meth}`~pyenphase.Envoy.update` method, not in the internal `_request` method. The Timeout setting applies to all requests issued by the internal `_request` method. Which is used by the {py:meth}`~pyenphase.Envoy.update` method as well.

```{literalinclude} ../src/pyenphase/const.py
:start-at: LOCAL_TIMEOUT
:end-at: )
```

(request_retry_policies_doc)=

## Request retry policy

The {py:meth}`~pyenphase.Envoy.request` method default retry setup is a mix of multiple retries for quick failures, a Timeout that has shown to be effective for most Envoy types and configurations and a max_delay for most cases. On average it will use 3 retries on time outs which is 4 attempts in total. The overall time to completely time out is upto 200 seconds worst case, if the last retry starts right before the 150 second mark and a 5 sec wait time. These settings apply to each {py:meth}`~pyenphase.Envoy.request` call. Each one starts fresh with the settings. Tuning settings can be done through the use of {py:meth}`~pyenphase.Envoy.set_retry_policy`.

(update_retry_policies_doc)=

## Update retry policy

The {py:meth}`~pyenphase.Envoy.update` method refreshes all data through the sequential activation of multiple [updaters](./updaters.md#updaters). Each updater collects a subset of data and may issue one or more {py:meth}`~pyenphase.Envoy.request` method calls. How many updaters are activated depends on the actual Envoy configuration and is determined by the {py:meth}`~pyenphase.Envoy.probe` method. Each {py:meth}`~pyenphase.Envoy.request` method call issued by the updaters use the retry settings as described [above](#retry-mechanism).

In the default setup, if any of the updaters requests raises a retried TimeoutError or aiohttp.ClientError error, the {py:meth}`~pyenphase.Envoy.update` method will abort and reraise these as {py:class}`~pyenphase.exceptions.EnvoyCommunicationError`. Any other error raises as is.

When observing {py:meth}`~pyenphase.Envoy.update` failing with {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` some tuning can be considered.

- If an endpoint never replies within the [timeout](#timeout_doc) consider increasing the timeout value.
- If an endpoint does not reply at moments, like during the [11pm timeout](./known_issues.md#daily-outage-at-11-pm), consider increasing the [max_delay](#max_delay) and a matching [max_attempts](#max_attempts).
- If overall time to timeout exceeds your needs and {py:meth}`~pyenphase.Envoy.update` raising {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` is less of an issue, consider lowering [max_attempts](#max_attempts), [max_delay](#max_delay) and / or [timeout](#timeout_doc).

Be aware changing timeout will affect all type of requests [^requests].

### Continue update

An alternative approach is based on the assumption that some endpoints requested during {py:meth}`~pyenphase.Envoy.update` may fail while others are successful. In de default setting this fails the overall call. This needs the {py:meth}`~pyenphase.Envoy.update` method to continue with the next updater if an updater fails on retries. This will result in missing (None or {}) data in the returned {py:class}`~pyenphase.EnvoyData`. Or even inconsistent updater data if the updater uses multiple requests and one fails. The application must be able to handle this.

Optionally, {py:meth}`~pyenphase.Envoy.update` can be used in a `continue_update` mode. In this mode it will continue with a next updater if one times out and [max_delay](#max_delay) seconds since start of update is not yet elapsed. In this way [max_delay](#max_delay) is used as maximum elapsed time within which a next updater may be activated or any updater request may be started, rather then an individual {py:meth}`~pyenphase.Envoy.request` call.

When using this with a lower number of retry attempts will let the {py:meth}`~pyenphase.Envoy.update` method continue getting other endpoints in case of timeouts. This may result in overall successful data retrieval, but will have `None` or `{}` or inconsistent data for the endpoints that timed-out, the application must be able to handle this. No {py:class}`~pyenphase.exceptions.EnvoyCommunicationError` is raised, unless all endpoints timed out. Instead {py:class}`~pyenphase.exceptions.EnvoyPartialUpdate` is raised if one or more udaters timed out. Make sure the catch EnvoyPartialUpdate before its parent classes EnvoyCommunicationError and EnvoyError.

```python
partial_update: bool = False
try:
    data = await envoy.update()
except EnvoyPartialUpdate as err:
    # catch EnvoyPartialUpdate first
    update_status = err.args[1]
    partial_data = envoy.data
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

```{note}
When using update() as a first discovery call after the Probe call or with Probe called from update(), do not use it with `continue_update` enabled as there is no way to distinguish between unavailable endpoints and endpoints that temporarily timed-out. Both will have `None` or `{}` in their data records.
```
