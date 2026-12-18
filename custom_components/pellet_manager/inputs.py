"""Translate unit-tagged samples into one primary reading and an optional comparison."""

from math import isfinite

from .model import estimate, seconds

# Entity ID endings of the ÖkoFEN Pellematic integration, used only as suggestions.
SUGGESTED_SUFFIXES = {
    "state": "_l_state",
    "feed": "_l_runtimeburner",
    "pause": "_l_resttimeburner",
    "modulation": "_l_modulation",
}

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


# Observed at an ÖkoFEN Pellematic: L_state 99 while L_statetext reads "Aus".
DEFAULT_INACTIVE = "99"


def inactive_codes(config):
    """Raw codes the user has confirmed mean no consumption, e.g. 99 for off."""
    active = active_codes(config)
    if "inactive" not in config:
        # Older entries without the option: never turn an active code inactive.
        return {int(DEFAULT_INACTIVE)} - active
    text = config["inactive"].strip()
    codes = {int(v.strip()) for v in text.split(",")} if text else set()
    if any(n < 0 or n > 4294967295 for n in codes) or codes & active:
        raise ValueError
    return codes


STATE_NAMES = {
    "dauerlauf": 0,
    "start": 1,
    "zuendung": 2,
    "softstart": 3,
    "leistungsbrand": 4,
    "nachlauf": 5,
    "aus": 6,
    "saugen": 7,
    "aschewarnung": 8,
    "pelletswarnung": 9,
    "pelletwarnung": 9,
    "pellswitch": 10,
    "stoerung": 11,
    "einmessen": 12,
}
SPELLING = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", " ": None, "-": None}
)


def state_code(config, raw):
    """A raw 4 is ambiguous. Only decode bits when explicitly configured."""
    text = str(raw).strip().casefold()
    name = text.translate(SPELLING)
    if not config.get("bitmask") and name in STATE_NAMES:
        return STATE_NAMES[name]
    number = float(text)
    if not number.is_integer() or not 0 <= number <= 4294967295:
        raise ValueError
    code = int(number)
    if code in inactive_codes(config):
        return code
    if config.get("bitmask"):
        # Exactly one known operating state, ignoring additional high flags.
        bits = code & ((1 << 13) - 1)
        if bits.bit_count() != 1:
            raise ValueError
        return bits.bit_length() - 1
    if code not in range(13) and code not in active_codes(config):
        raise ValueError
    return code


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
    if key == "state" and not unit:
        return state_code(config, raw)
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
    raise ValueError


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
