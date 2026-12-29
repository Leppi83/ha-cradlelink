"""One independent webhook per sender."""
import asyncio
import logging
import re
from homeassistant.core import callback
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import webhook
from . import DOMAIN

_LOGGER = logging.getLogger(__name__)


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

    async def async_step_reconfigure(self, user_input=None):
        """Keep the original webhook active throughout pairing."""
        entry = self._get_reconfigure_entry()
        if user_input is None:
            return self.async_show_form(
                step_id="reconfigure",
                data_schema=vol.Schema({vol.Required("enable", default=True): bool}),
            )
        if not user_input["enable"]:
            return self.async_update_reload_and_abort(entry, data_updates={"media": None})
        return await self.async_step_sender()

    async def async_step_sender(self, user_input=None):
        from homeassistant.components import zeroconf
        from zeroconf import ServiceStateChange
        from zeroconf.asyncio import AsyncServiceBrowser
        from .receiver import Pairing, resolve

        azc = await zeroconf.async_get_async_instance(self.hass)
        if user_input is None:
            kind = "_cradlepair._tcp.local."
            names = set()

            def discovered(zeroconf, service_type, name, state_change):
                label = name.removesuffix("." + kind)
                if state_change == ServiceStateChange.Removed:
                    names.discard(label)
                elif re.fullmatch(r"CL-[0-9a-f]{8}", label):
                    names.add(label)

            browser = AsyncServiceBrowser(azc.zeroconf, kind, handlers=[discovered])
            try:
                await asyncio.sleep(2)
            finally:
                await browser.async_cancel()
            if not names:
                return self.async_abort(reason="no_sender")
            return self.async_show_form(step_id="sender", data_schema=vol.Schema({
                vol.Required("sender"): vol.In(sorted(names))
            }))

        pairing = self._pairing = Pairing(user_input["sender"])
        step = "resolve"
        try:
            async with asyncio.timeout(10):
                address = await resolve(azc, pairing.name, pairing=pairing)
                step = "tcp_connect"
                streams = await asyncio.open_connection(*address)
                step = "exchange"
                self._code = await pairing.begin(*streams)
        except Exception as error:
            _LOGGER.warning("Pairing failed at %s (%s)", step, type(error).__name__)
            pairing.close()
            return self.async_abort(reason="pair_failed")
        return await self.async_step_compare()

    async def async_step_compare(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="compare",
                description_placeholders={"code": self._code},
                data_schema=vol.Schema({vol.Required("matches", default=False): bool}))
        from .receiver import MediaProfileRequired, PairingDeclined

        try:
            if not user_input["matches"]:
                return self.async_abort(reason="mismatch")
            async with asyncio.timeout(60):
                record = await self._pairing.confirm()
        except Exception as error:
            _LOGGER.warning("Pairing failed at %s (%s)", "confirm", type(error).__name__)
            if isinstance(error, MediaProfileRequired):
                reason = "pair_profile"
            elif isinstance(error, PairingDeclined):
                reason = "pair_declined"
            elif isinstance(error, TimeoutError):
                reason = "pair_timeout"
            elif isinstance(error, (asyncio.IncompleteReadError, ConnectionError)):
                reason = "pair_closed"
            else:
                reason = "pair_invalid"
            return self.async_abort(reason=reason)
        finally:
            self._pairing.close()
        return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data_updates={"media": record})

    @callback
    def async_remove(self):
        if pairing := getattr(self, "_pairing", None):
            pairing.close()
        super().async_remove()
