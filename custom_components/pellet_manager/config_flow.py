"""Configure sensor inputs and calibration."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from . import DOMAIN, SOURCES
from .model import seconds

SENSOR = EntitySelector(EntitySelectorConfig(domain="sensor"))
POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0, min_included=False, max=1e6))
PRICE = vol.All(vol.Coerce(float), vol.Range(min=0, max=1e6))


def tuning(values):
    return {
        vol.Required("auger", default=values.get("auger", 9.42)): POSITIVE,
        vol.Optional("price", default=values.get("price", 0)): PRICE,
    }


class PelletFlow(config_entries.ConfigFlow, domain=DOMAIN):
    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            d = user_input
            ids = [d[k] for k in SOURCES]
            states = [self.hass.states.get(key) for key in ids]
            if (
                len(set(ids)) != 3
                or any(s is None for s in states)
                or any(not valid_duration(s) for s in states[1:])
                or states[0].attributes.get("unit_of_measurement") not in (None, "")
                or not valid_code(states[0].state)
            ):
                errors["base"] = "sources"
            elif not (
                d["confirm"]
                and d["name"].strip()
                and 0 <= d["stock"] <= d["capacity"]
                and 0 <= d["threshold"] <= d["capacity"]
            ):
                errors["base"] = "stock"
            else:
                await self.async_set_unique_id("|".join(ids))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=d["name"].strip(),
                    data={k: v for k, v in d.items() if k != "confirm"},
                )
        schema = vol.Schema(
            {
                vol.Required("name", default="Pellet Manager"): str,
                **{vol.Required(key): SENSOR for key in SOURCES},
                vol.Required("capacity", default=6000): POSITIVE,
                vol.Required("stock"): vol.Coerce(float),
                vol.Required("confirm", default=False): bool,
                vol.Required("threshold", default=400): vol.Coerce(float),
                **tuning({}),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


def valid_duration(state):
    try:
        seconds(state.state, state.attributes.get("unit_of_measurement"))
    except (ValueError, KeyError, OverflowError):
        return False
    return True


def valid_code(value):
    try:
        return float(value) in range(13)
    except ValueError:
        return False


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        entry = self.config_entry
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(tuning({**entry.data, **entry.options})),
        )
