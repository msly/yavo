# Validate a JSON batch configuration

This ordinary Yavo program reads only the explicit UTF-8 file (at most 65,536
bytes). It validates the input and prints the effective settings. It never
executes a job, reads environment settings or discovers configuration files.

```sh
yavo build examples/json-config-check/main.yv --release -o ./json-config-check
printf '%s\n' '{"batchSize":64,"dryRun":true}' > batch.json
./json-config-check batch.json
# batchSize=64 dryRun=true
python3 -B examples/json-config-check/check.py ./json-config-check
```

The library selects an object with only the allowed decoded root keys. It
rejects duplicates, including `"batchSize"` together with `"\u0062atchSize"`
(the second spelling uses one JSON Unicode escape), without applying this
policy recursively. Depth is capped at 8. An invalid member value is reported
before its key policy. An unknown or repeated key is reported at the opening
quote before checking later members. All byte positions are zero-based.

The app then requires `batchSize` as a JSON integer from 1 to 4096. It defaults
`dryRun` to false **only if absent**; null and quoted booleans are invalid.
Exit codes: 0 valid, 1 file I/O, 2 usage or invalid configuration.
