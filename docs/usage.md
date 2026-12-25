# Usage

The pyenphase package provides the [Envoy class](#pyenphase.Envoy) to collect data from an [Envoy / Enphase IQ Gateway](https://enphase.com/store/communication). To use this package, import classes and modules from it:

```python
from pyenphase import Envoy, EnvoyData

envoy: Envoy = Envoy(host)
await envoy.setup()

await envoy.authenticate(username=username, password=password, token=token)
data: EnvoyData = await envoy.update()

await envoy.close()
```

```{toctree}
:maxdepth: 3
:hidden:

usage_intro
usage_authentication
envoy_options
requests
client
usage_retry_policy
advanced

```
