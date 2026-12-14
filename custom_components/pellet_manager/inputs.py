"""Translate unit-tagged samples into one primary reading and an optional comparison."""

from math import isfinite

from .model import estimate, seconds

MODELS = {
    "auger": ("state", "feed", "pause"),
    "modulation": ("state", "modulation"),
    "levels": ("state", "level"),
    "counter": ("counter",),
}


def sources(config):
    keys = MODELS[config.get("model", "auger")]
    if "feed" in keys and config.get("modulation"):
        return (*keys, "modulation")
    return keys


def active_codes(config):
    codes = {int(v.strip()) for v in config.get("active", "4").split(",")}
    if not codes or any(n < 0 or n > 65535 for n in codes):
        raise ValueError
    return codes


def level_rates(config):
    rates = {}
    for pair in config.get("rates", "").split(","):
        key, value = map(float, pair.split("="))
        if not isfinite(key) or not 0 <= value <= 1e6 or key in rates:
            raise ValueError
        rates[key] = value
    return rates


def modulation(config, reading):
    value, unit = reading
    percent = float(value)
    if unit != "%" or not 0 <= percent <= 100:
        raise ValueError
    return (
        config.get("power", 20)
        * percent
        / (100 * config.get("heat", 4.8) * config.get("efficiency", 0.9))
    )


def parse_input(config, key, reading):
    """Validate one source independently of other, possibly missing readings."""
    raw, unit = reading
    unit = unit.strip() if unit else None
    if key in ("feed", "pause"):
        return seconds(raw, unit)
    if key == "modulation":
        return modulation(config, (raw, unit))
    value = float(raw)
    if not isfinite(value):
        raise ValueError
    if key == "counter":
        kg = value * {"kg": 1, "t": 1000, "g": 0.001}[unit]
        if not isfinite(kg) or kg < 0:
            raise ValueError
        return kg
    if unit:
        raise ValueError
    if key == "level":
        return level_rates(config)[value]
    if (
        key != "state"
        or not value.is_integer()
        or (value not in range(13) and value not in active_codes(config))
    ):
        raise ValueError
    return value


def primary(config, values):
    model = config.get("model", "auger")
    parsed = {key: parse_input(config, key, values[key]) for key in MODELS[model]}
    if model == "counter":
        return parsed["counter"]
    active = parsed["state"] in active_codes(config)
    if model == "auger":
        return estimate(
            4 if active else 5, parsed["feed"], parsed["pause"], config["auger"]
        )
    return parsed["modulation" if model == "modulation" else "level"] if active else 0.0
