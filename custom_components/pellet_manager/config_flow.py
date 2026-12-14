"""Configure sensor inputs and calibration."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from . import DOMAIN
from .inputs import MODELS, active_codes, level_rates, modulation, primary, sources

SENSOR = EntitySelector(EntitySelectorConfig(domain="sensor"))
POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0.0001, max=1e6))
PRICE = vol.All(vol.Coerce(float), vol.Range(min=0, max=1e6))
FRACTION = vol.All(vol.Coerce(float), vol.Range(min=0.001, max=1))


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
        schema[vol.Optional("active", default=values.get("active", "4"))] = str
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


def valid_settings(config):
    try:
        if config.get("model") != "counter":
            active_codes(config)
        if config.get("model") == "levels":
            level_rates(config)
    except ValueError:
        return False
    return True


def valid_inputs(hass, config):
    try:
        ids = [config[key] for key in sources(config)]
        if len(set(ids)) != len(ids):
            return False
        values = {}
        for key in sources(config):
            state = hass.states.get(config[key])
            if not state:
                return False
            values[key] = (state.state, state.attributes.get("unit_of_measurement"))
        if "modulation" in values:
            modulation(config, values["modulation"])
        return primary(config, values) is not None
    except (ValueError, KeyError, OverflowError, TypeError):
        return False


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
            if not valid_settings(d) or not valid_inputs(self.hass, d):
                errors["base"] = "sources"
            elif not (
                d["confirm"]
                and d["name"].strip()
                and 0 <= d["stock"] <= d["capacity"]
                and 0 <= d["threshold"] <= d["capacity"]
            ):
                errors["base"] = "stock"
            else:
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
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        values = {**entry.data, **entry.options}
        if user_input is not None and valid_settings({**values, **user_input}):
            return self.async_create_entry(
                title="", data={**entry.options, **user_input}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(tuning(values)),
            errors={"base": "sources"} if user_input else {},
        )
