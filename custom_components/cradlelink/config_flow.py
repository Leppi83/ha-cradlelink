"""One independent webhook per sender."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import webhook
from . import DOMAIN


class CradleLinkFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            name = user_input["name"].strip()
            if name and len(name) <= 64:
                self._data = {**user_input, "name": name, "webhook_id": webhook.async_generate_id()}
                return await self.async_step_connect()
            errors["name"] = "invalid_name"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("name", default="CradleLink"): str,
                vol.Required("local_only", default=True): bool,
            }),
            errors=errors,
        )

    async def async_step_connect(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title=self._data["name"], data=self._data)
        return self.async_show_form(
            step_id="connect",
            data_schema=vol.Schema({}),
            description_placeholders={"webhook_id": self._data["webhook_id"]},
        )
