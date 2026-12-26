"""Configure sensor inputs and calibration."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from . import DOMAIN
from .inputs import (
    DEFAULT_INACTIVE,
    MODELS,
    SUGGESTED_SUFFIXES,
    active_codes,
    inactive_codes,
    level_rates,
    parse_input,
    sources,
)
from .model import UNITS
from .suction import parse_times

SENSOR = EntitySelector(EntitySelectorConfig(domain="sensor"))
POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0.0001, max=1e6))
PRICE = vol.All(vol.Coerce(float), vol.Range(min=0, max=1e6))
FRACTION = vol.All(vol.Coerce(float), vol.Range(min=0.001, max=1))
THRESHOLD = vol.All(vol.Coerce(float), vol.Range(min=0, max=1e6))


def tuning(values, initial=False):
    model = values.get("model", "auger")
    schema = {
        vol.Optional("price", default=values.get("price", 0)): PRICE,
        vol.Optional("freshness", default=values.get("freshness", 300)): vol.All(
            vol.Coerce(int), vol.Range(min=30, max=86400)
        ),
    }
    if model == "auger":
        schema[vol.Required("auger", default=values.get("auger", 9.42))] = POSITIVE
        schema[vol.Optional("alpha", default=values.get("alpha", 0.15))] = FRACTION
    if model != "counter":
        schema[vol.Optional("bitmask", default=values.get("bitmask", False))] = bool
        schema[vol.Optional("active", default=values.get("active", "4"))] = str
        schema[
            vol.Optional("inactive", default=values.get("inactive", DEFAULT_INACTIVE))
        ] = str
    if model == "levels":
        schema[
            vol.Optional(
                "rates",
                default=values.get("rates", "1=0.36,2=0.72,3=1.08,4=1.44,5=1.8"),
            )
        ] = str
    if model == "modulation" or (
        model == "auger" and (initial or values.get("modulation"))
    ):
        for key, default in (("power", 20), ("heat", 4.8), ("efficiency", 0.9)):
            schema[vol.Optional(key, default=values.get(key, default))] = (
                FRACTION if key == "efficiency" else POSITIVE
            )
    return schema


SUCTION = {
    "suction_code": (7, 0, 65535),
    "suction_min": (30, 1, 3600),
    "suction_max": (1800, 60, 86400),
    "hopper": (0, 0, 1000),
}


def suction_schema(values):
    if values.get("model", "auger") == "counter":
        return {}
    return {
        vol.Optional("suction", default=values.get("suction", False)): bool,
        vol.Optional("suction_times", default=values.get("suction_times", "")): str,
        **{
            vol.Optional(key, default=values.get(key, default)): vol.All(
                vol.Coerce(int if key == "suction_code" else float),
                vol.Range(min=low, max=high),
            )
            for key, (default, low, high) in SUCTION.items()
        },
    }


def runtime_errors(hass, config):
    """Optional cumulative burner hours that bridge data gaps."""
    entity_id = config.get("runtime")
    if not entity_id or config.get("model", "auger") == "counter":
        return {}
    if entity_id in (config.get(key) for key in sources(config)):
        return {"runtime": "duplicate"}
    state = hass.states.get(entity_id)
    if state is None:
        return {"runtime": "missing_entity"}
    unit = (state.attributes.get("unit_of_measurement") or "").strip()
    if state.state in ("unknown", "unavailable") and not unit:
        return {}
    if unit not in UNITS:
        return {"runtime": "invalid_runtime"}
    if state.state not in ("unknown", "unavailable"):
        try:
            parse_input(config, "feed", (state.state, unit))
        except (ValueError, KeyError, TypeError, OverflowError):
            return {"runtime": "invalid_runtime"}
    return {}


def suction_errors(config):
    """Suction must be a state that never counts as consumption."""
    errors = {}
    if not config.get("suction"):
        return errors
    try:
        parse_times(config.get("suction_times", ""))
    except ValueError:
        errors["suction_times"] = "invalid_times"
    if config.get("suction_min", 30) >= config.get("suction_max", 1800):
        errors["suction_max"] = "suction_limits"
    try:
        if config.get("suction_code", 7) in active_codes(config):
            errors["suction_code"] = "suction_active"
    except ValueError:
        pass
    return errors


def suggested_sources(hass, model):
    """Prefill sources whose entity ID ending identifies exactly one sensor."""
    ids = hass.states.async_entity_ids("sensor")
    found = {}
    for key in MODELS[model]:
        suffix = SUGGESTED_SUFFIXES.get(key)
        matches = [i for i in ids if suffix and i.endswith(suffix)]
        if len(matches) == 1:
            found[key] = matches[0]
    return found


def settings_errors(config):
    errors = {}
    if config.get("model") != "counter":
        try:
            active_codes(config)
        except ValueError:
            errors["active"] = "invalid_codes"
        else:
            try:
                inactive_codes(config)
            except ValueError:
                errors["inactive"] = "invalid_inactive"
    if config.get("model") == "levels":
        try:
            level_rates(config)
        except ValueError:
            errors["rates"] = "invalid_rates"
    return errors


def source_errors(hass, config):
    """Check configuration without requiring a valid live firing cycle."""
    errors = settings_errors(config)
    if errors:
        return errors
    seen = {}
    for key in sources(config):
        entity_id = config[key]
        if entity_id in seen:
            errors[key] = errors[seen[entity_id]] = "duplicate"
            continue
        seen[entity_id] = key
        state = hass.states.get(entity_id)
        if state is None:
            errors[key] = "missing_entity"
            continue
        unit = (state.attributes.get("unit_of_measurement") or "").strip()
        waiting = state.state in ("unknown", "unavailable")
        if waiting and not unit:
            continue
        if key in ("feed", "pause") and unit not in UNITS:
            errors[key] = "duration_unit"
        elif key == "modulation" and unit != "%":
            errors[key] = "invalid_modulation"
        elif key == "counter" and unit not in ("kg", "t", "g"):
            errors[key] = "invalid_counter"
        elif key in ("state", "level") and unit:
            errors[key] = "unitless"
        elif not waiting:
            try:
                parse_input(config, key, (state.state, unit))
            except (ValueError, KeyError, TypeError, OverflowError):
                errors[key] = (
                    "duration_value" if key in ("feed", "pause") else f"invalid_{key}"
                )
    return errors


class PelletFlow(config_entries.ConfigFlow, domain=DOMAIN):
    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()

    async def async_step_user(self, user_input=None):
        if user_input:
            self.model = user_input["model"]
            return await self.async_step_setup()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required("model", default="auger"): vol.In(list(MODELS))}
            ),
        )

    async def async_step_setup(self, user_input=None):
        errors = {}
        if user_input:
            d = {"model": self.model, **user_input}
            errors = source_errors(self.hass, d)
            if not (
                d["confirm"]
                and d["name"].strip()
                and 0 <= d["stock"] <= d["capacity"]
                and 0 <= d["threshold"] <= d["capacity"]
            ):
                errors["base"] = "stock"
            if not errors:
                keys = MODELS[d.get("model", "auger")]
                await self.async_set_unique_id("|".join(d[k] for k in keys))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=d["name"].strip(),
                    data={k: v for k, v in d.items() if k != "confirm"},
                )
        schema = vol.Schema(
            {
                vol.Required("name", default="Pellet Manager"): str,
                **{vol.Required(key): SENSOR for key in MODELS[self.model]},
                **(
                    {vol.Optional("modulation"): SENSOR}
                    if self.model == "auger"
                    else {}
                ),
                vol.Required("capacity", default=6000): POSITIVE,
                vol.Required("stock"): vol.Coerce(float),
                vol.Required("confirm", default=False): bool,
                vol.Required("threshold", default=400): vol.Coerce(float),
                **tuning({"model": self.model}, True),
            }
        )
        return self.async_show_form(
            step_id="setup",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or suggested_sources(self.hass, self.model)
            ),
            errors=errors,
        )


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        values = {**entry.data, **entry.options}
        if (
            values.get("model", "auger") == "auger"
            and entry.state is ConfigEntryState.LOADED
        ):
            # Show the rate in use, including an applied calibration.
            values["auger"] = entry.runtime_data.capacity
        errors = {}
        if user_input is not None:
            merged = {**values, **user_input}
            if "runtime" not in user_input:
                merged.pop("runtime", None)
            errors = settings_errors(merged)
            errors.update(suction_errors(merged))
            errors.update(runtime_errors(self.hass, merged))
            if user_input["threshold"] > entry.data["capacity"]:
                errors["threshold"] = "threshold"
            if not errors:
                data = {**entry.options, **user_input}
                # A cleared optional selector is left out of user_input.
                if "runtime" not in user_input:
                    data.pop("runtime", None)
                return self.async_create_entry(title="", data=data)
        schema = {
            vol.Required("threshold", default=values["threshold"]): THRESHOLD,
            **tuning(values),
        }
        suggested = user_input
        if values.get("model", "auger") != "counter":
            schema[vol.Optional("runtime")] = SENSOR
            # Only an existing choice: bridging must be switched on deliberately.
            if suggested is None and values.get("runtime"):
                suggested = {"runtime": values["runtime"]}
        schema.update(suction_schema(values))
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(schema), suggested
            ),
            errors=errors,
        )
