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


def primary(config, values):
    model = config.get("model", "auger")
    if model == "counter":
        value, unit = values["counter"]
        kg = float(value) * {"kg": 1, "t": 1000, "g": 0.001}[unit]
        if not isfinite(kg) or kg < 0:
            raise ValueError
        return kg
    raw, unit = values["state"]
    code = float(raw)
    active = active_codes(config)
    if unit or not code.is_integer() or (code not in range(13) and code not in active):
        raise ValueError
    if model == "auger":
        return estimate(
            4 if code in active else 5,
            seconds(*values["feed"]),
            seconds(*values["pause"]),
            config["auger"],
        )
    if model == "modulation":
        rate = modulation(config, values["modulation"])
    else:
        level, unit = values["level"]
        if unit:
            raise ValueError
        rate = level_rates(config)[float(level)]
    return rate if code in active else 0.0
