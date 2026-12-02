"""Account login, permit/street choice, reauthentication and options."""

import logging

import probatio as vol
import aiohttp

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .auth import PaysmartiAuthenticator
from .const import ALLOWED_HOSTS, DOMAIN
from .discovery import discover_context, list_permits
from .models import AuthenticationFailed, DiscoveryChoiceRequired, InteractiveChallenge, UnexpectedPage, UnexpectedRedirect
from .session import create_paysmarti_session

_LOGGER = logging.getLogger(__name__)
# These messages are authored in auth.py. Never log an unknown exception
# message: a future site or library error could contain private form data.
_SAFE_AUTH_FAILURE_REASONS = frozenset({
    "Ambiguous federation handoff",
    "Authentication redirect has no target",
    "Authentication request failed",
    "Unexpected federation method",
    "Login did not establish a session",
    "Account session was not established",
    "Visitor session was not established",
    "Visitor permit form unavailable",
    "Authentication handoff exceeded redirect limit",
    "Login handoff unavailable",
    "Login page unavailable",
    "Visitor handoff returned to login",
    "Login required",
})


def _log_auth_failure(exc: AuthenticationFailed) -> None:
    reason = str(exc)
    if reason not in _SAFE_AUTH_FAILURE_REASONS:
        reason = "Unclassified authentication failure"
    _LOGGER.warning("Paysmarti authentication failed: %s", reason)

_ACCOUNT = vol.Schema({
    vol.Required("email"): str,
    vol.Required("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
})


class PaysmartiVisitorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure a Paysmarti account from fresh, validated site data."""

    VERSION = 1

    def __init__(self) -> None:
        self._session = None
        self._credentials = None
        self._permit = None
        self._street = None

    @callback
    def async_remove(self) -> None:
        """Release cookies if the user abandons a choice step."""
        if self._session is not None:
            self._session.detach()
            self._session = None
        super().async_remove()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PaysmartiVisitorOptionsFlow(config_entry)

    async def _close(self):
        if self._session is not None:
            self._session.detach()
            self._session = None

    async def _discover(self):
        try:
            context = await discover_context(self._session, self._permit, self._street)
        except DiscoveryChoiceRequired as exc:
            if exc.stage == "permit":
                self._permit_choices = {option.label for option in exc.options}
                return self.async_show_form(step_id="permit", data_schema=vol.Schema({vol.Required("permit"): vol.In(sorted(self._permit_choices))}))
            self._street_choices = {option.label for option in exc.options}
            return self.async_show_form(step_id="street", data_schema=vol.Schema({vol.Required("street"): vol.In(sorted(self._street_choices))}))
        except (UnexpectedPage, UnexpectedRedirect, aiohttp.ClientError, TimeoutError, OSError):
            await self._close()
            return self.async_abort(reason="booking_context_changed")
        await self._close()
        email, password = self._credentials
        return self.async_create_entry(
            title=email,
            data={"email": email, "password": password,
                  "permit_label": context.permit_label, "street_label": context.street_label},
        )

    async def async_step_user(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT)
        email = user_input["email"].strip().lower()
        if any(entry.data.get("email", "").lower() == email for entry in self.hass.config_entries.async_entries(DOMAIN)):
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT, errors={"base": "already_configured"})
        if await self.async_set_unique_id(email):
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT, errors={"base": "already_configured"})
        self._credentials = (email, user_input["password"])
        self._session = create_paysmarti_session(self.hass)
        try:
            await PaysmartiAuthenticator(self._session, ALLOWED_HOSTS).login(*self._credentials)
        except AuthenticationFailed as exc:
            _log_auth_failure(exc)
            await self._close()
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT, errors={"base": "invalid_auth"})
        except InteractiveChallenge:
            await self._close()
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT, errors={"base": "login_challenge"})
        except (UnexpectedRedirect, aiohttp.ClientError, TimeoutError, OSError):
            await self._close()
            return self.async_show_form(step_id="user", data_schema=_ACCOUNT, errors={"base": "cannot_connect"})
        return await self._discover()

    async def async_step_permit(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="permit", data_schema=vol.Schema({vol.Required("permit"): vol.In(sorted(self._permit_choices))}))
        if user_input["permit"] not in self._permit_choices:
            return await self.async_step_permit()
        self._permit = user_input["permit"]
        return await self._discover()

    async def async_step_street(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="street", data_schema=vol.Schema({vol.Required("street"): vol.In(sorted(self._street_choices))}))
        if user_input["street"] not in self._street_choices:
            return await self.async_step_street()
        self._street = user_input["street"]
        return await self._discover()

    async def async_step_reauth(self, entry_data):
        return self.async_show_form(step_id="reauth_confirm", data_schema=_ACCOUNT)

    async def async_step_reauth_confirm(self, user_input=None):
        if user_input is None:
            return await self.async_step_reauth(None)
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="account_missing")
        email = user_input["email"].strip().lower()
        if email != entry.data["email"].lower():
            return self.async_show_form(step_id="reauth_confirm", data_schema=_ACCOUNT, errors={"base": "account_mismatch"})
        session = create_paysmarti_session(self.hass)
        try:
            await PaysmartiAuthenticator(session, ALLOWED_HOSTS).login(email, user_input["password"])
        except AuthenticationFailed as exc:
            _log_auth_failure(exc)
            return self.async_show_form(step_id="reauth_confirm", data_schema=_ACCOUNT, errors={"base": "invalid_auth"})
        except InteractiveChallenge:
            return self.async_show_form(step_id="reauth_confirm", data_schema=_ACCOUNT, errors={"base": "login_challenge"})
        except (UnexpectedPage, UnexpectedRedirect, aiohttp.ClientError, TimeoutError, OSError):
            return self.async_show_form(step_id="reauth_confirm", data_schema=_ACCOUNT, errors={"base": "cannot_connect"})
        finally:
            session.detach()
        return self.async_update_reload_and_abort(
            entry, data_updates={"email": email, "password": user_input["password"]}
        )


class PaysmartiVisitorOptionsFlow(config_entries.OptionsFlow):
    """Choose the live permit and street, including after renewal."""

    def __init__(self, entry):
        self._entry = entry
        self._session = None
        self._choices = ()
        self._permit = None
        self._save = False
        self._street_choices = set()

    @callback
    def async_remove(self) -> None:
        if self._session is not None:
            self._session.detach()
            self._session = None
        super().async_remove()

    async def _close(self):
        if self._session is not None:
            self._session.detach()
            self._session = None

    def _schema(self):
        labels = [choice.label for choice in self._choices]
        default = self._entry.data.get("permit_label")
        if default not in labels:
            default = labels[0] if labels else None
        fields = {vol.Optional("enable_save_new", default=self._entry.options.get("enable_save_new", False)): bool}
        if labels:
            fields[vol.Required("permit", default=default)] = vol.In(labels)
        return vol.Schema(fields)

    async def _finish(self, context):
        await self._close()
        data = {**self._entry.data, "permit_label": context.permit_label,
                "street_label": context.street_label}
        self.hass.config_entries.async_update_entry(self._entry, data=data)
        await self.hass.config_entries.async_reload(self._entry.entry_id)
        return self.async_create_entry(data={"enable_save_new": self._save})

    async def _discover(self, street):
        try:
            context = await discover_context(self._session, self._permit, street)
        except DiscoveryChoiceRequired as exc:
            if exc.stage != "street":
                await self._close()
                return self.async_show_form(step_id="init", data_schema=self._schema(),
                                            errors={"base": "booking_context_changed"})
            self._street_choices = {option.label for option in exc.options}
            return self.async_show_form(step_id="street", data_schema=vol.Schema({
                vol.Required("street"): vol.In(sorted(self._street_choices))}))
        except UnexpectedPage as exc:
            if exc.stage == "street" and street is not None:
                return await self._discover(None)
            await self._close()
            return self.async_show_form(step_id="init", data_schema=self._schema(),
                                        errors={"base": "booking_context_changed"})
        except (UnexpectedRedirect, aiohttp.ClientError, TimeoutError, OSError):
            await self._close()
            return self.async_show_form(step_id="init", data_schema=self._schema(),
                                        errors={"base": "cannot_connect"})
        return await self._finish(context)

    async def async_step_init(self, user_input=None):
        if self._session is None:
            self._session = create_paysmarti_session(self.hass)
            try:
                await PaysmartiAuthenticator(self._session, ALLOWED_HOSTS).login(
                    self._entry.data["email"], self._entry.data["password"])
                self._choices = await list_permits(self._session)
            except AuthenticationFailed as exc:
                _log_auth_failure(exc)
                await self._close()
                return self.async_show_form(step_id="init", data_schema=self._schema(),
                                            errors={"base": "invalid_auth"})
            except InteractiveChallenge:
                await self._close()
                return self.async_show_form(step_id="init", data_schema=self._schema(),
                                            errors={"base": "login_challenge"})
            except (UnexpectedPage, UnexpectedRedirect, aiohttp.ClientError, TimeoutError, OSError):
                await self._close()
                return self.async_show_form(step_id="init", data_schema=self._schema(),
                                            errors={"base": "cannot_connect"})
        if user_input is None:
            return self.async_show_form(step_id="init", data_schema=self._schema())
        permit = user_input.get("permit")
        if permit not in {choice.label for choice in self._choices}:
            return self.async_show_form(step_id="init", data_schema=self._schema(),
                                        errors={"permit": "booking_context_changed"})
        self._permit = permit
        self._save = user_input.get("enable_save_new", False) is True
        return await self._discover(self._entry.data.get("street_label"))

    async def async_step_street(self, user_input=None):
        schema = vol.Schema({vol.Required("street"): vol.In(sorted(self._street_choices))})
        if user_input is None:
            return self.async_show_form(step_id="street", data_schema=schema)
        if user_input.get("street") not in self._street_choices:
            return self.async_show_form(step_id="street", data_schema=schema,
                                        errors={"street": "booking_context_changed"})
        return await self._discover(user_input["street"])
