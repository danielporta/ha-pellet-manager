# Pellet Manager for Home Assistant

## Goal
Implement an independent custom Home Assistant integration (`pellet_manager`), installable as a custom HACS repository. Estimate pellet consumption for boilers without native stock estimation. Initially support an existing ÖkoFEN integration by subscribing to Home Assistant entities, not by polling the boiler again. Keep the integration generic enough to support other boilers later.

## Reference installation and observations
- ÖkoFEN Pellematic PES 20, 20 kW, model year 2023, Pelletronic Touch V4.00b.
- Suction feed with intermediate hopper; CAP ZW enabled, CAP RA and weighing system disabled. Native ZWB consumption calculation is not available in the observed menu. Cause not conclusively confirmed.
- Storage capacity 6000 kg; low-stock threshold 400 kg. Actual stock is unknown and must be entered by the user. Native stock sensor stays at 6000 kg and is not reliable for this installation.
- Existing integration: https://github.com/dominikamann/oekofen-pellematic-compact
- Actual HA entity IDs (examples only; never hard-code into production):
  - `sensor.heizungsraum_pellematic_pellematic_1_l_runtimeburner` (s)
  - `sensor.heizungsraum_pellematic_pellematic_1_l_resttimeburner` (s)
  - `sensor.heizungsraum_pellematic_pellematic_1_l_state` (numeric code)
  - `sensor.heizungsraum_pellematic_pellematic_1_l_modulation` (%)
  - `sensor.heizungsraum_pellematic_pellematic_1_l_runtime` (h, cumulative)
  - `sensor.heizungsraum_pellematic_pellematic_1_l_storage_max` (kg)
- Example raw JSON metadata during full firing: `L_runtimeburner={val:7726,unit:"zs",factor:0.01}`, `L_resttimeburner={val:8000,unit:"zs",factor:0.01}`, `L_state=4`, `L_modulation=100`. Interpreting zs as tenths of a second gives 7.726 s and 8.0 s. Verify upstream conversion using nonzero HA readings before relying on absolute timing. The ratio is unchanged if both channels have the same scaling.
- During afterrun the observed HA values were 0 s, 0 s, state 5, modulation 0%.
- State mapping from device: 0 Dauerlauf, 1 Start, 2 Zuendung, 3 Softstart, 4 Leistungsbrand, 5 Nachlauf, 6 Aus, 7 Saugen, 8 ash warning, 9 pellet warning, 10 Pell Switch, 11 Störung, 12 Einmessen. Observed in HA: L_state=99 while L_statetext="Aus" (off). Further values not validated.

## Estimation model
For validated active firing and valid timings: rate_kg_h = auger_capacity_kg_h * feed_seconds / (feed_seconds + pause_seconds). No double multiplication by modulation; modulation can be used as an alternative model later. Starting estimate for auger capacity: 9.42 kg/h (20 kW / (4.8 kWh/kg * 0.90) divided by 7726/(7726+8000)); not measured or a manufacturer specification. Treat output as an estimate. Make calibration adjustable. Initial implementation counts state 4 only unless evidence supports additional states; explicitly disclose potential undercount from ignition/softstart and validate state 0 before enabling it. For valid inactive states rate is zero; missing/unavailable/invalid/stale data must not silently become zero or be integrated over gaps. Avoid extrapolation across downtime. Track data coverage and estimation quality. Use elapsed time and a documented integration method; test boundary conditions and state transitions. Persist totals and stock safely across restarts without integrating a stale interval.

## MVP
1. HACS-compatible repository layout under `custom_components/pellet_manager/`, manifest, config flow, translations (de/en), README, license proposal (MIT, confirm before publishing), tests, GitHub Actions.
2. Config flow: select source entities, storage capacity, estimated stock (explicit confirmation), warning threshold, auger calibration, optional price EUR/t. Use entity selectors and avoid hardcoded device names. Validate compatible units and ranges; no secrets required.
3. Expose instantaneous estimated consumption kg/h, cumulative estimated consumption kg, remaining estimated stock kg, percentage, warning binary sensor, coverage/quality. Set stock and add delivery via validated actions, persist an audit trail or minimal transaction metadata; reject impossible amounts or clearly report overcapacity. Use proper HA units and state classes for statistics. Allow calibration changes to apply prospectively, not rewrite historical consumption.
4. Add daily/monthly/yearly consumption and cost estimates (current price basis explicitly documented), optional range forecast and dashboard YAML using built-in cards. Avoid double counting. Do not edit an existing dashboard automatically. Native Utility Meter can be used if appropriate.
5. Provide tests: calculation, zero denominator, state changes, unavailable/stale data, restart, delivery, stock correction, calibration, multiple config entries, unit conversion. Pin/document test compatibility; validate HACS packaging and supported HA version against current official docs. Set up CI without claiming tests passed unless executed.

## Constraints
- Read-only with respect to the boiler; never issue JSON/Modbus writes or change safety, combustion or service settings.
- No IP addresses, passwords, private location, or full production dumps in Git. Synthetic test fixtures only.
- Follow Home Assistant async/config entry lifecycle and unload listeners cleanly. Separate pure calculation logic from HA adapters and persistent storage.
- Prefer small reviewable commits, tagged releases, reproducible tests; do not enable unattended installation or publish the repository without explicit approval.
- Before coding, inspect current HA developer docs and HACS integration publishing docs. Start with a brief implementation plan and a minimal vertical slice; run tests and report limitations. Do not claim a working production integration until tested in the reference HA instance.
