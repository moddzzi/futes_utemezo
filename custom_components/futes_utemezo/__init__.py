"""Fűtés ütemező – naptáras séma, hőmérő–konnektor párosítás, védelem."""
from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
URL = "/futes_utemezo_static"
PANEL = "futes"
TOL = 0.3          # hiszterézis (°C)
MIN_SWITCH = 180   # két be/ki kapcsolás között legalább ennyi másodperc (leállításra nem vonatkozik)
NODATA_ALARM = 10  # ennyi perc adathiány után jelez a rendszer


def _day(d):
    return d.strftime("%Y-%m-%d")


class Controller:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = Store(hass, 1, DOMAIN)
        self.data: dict = {}
        self.alarms: dict = {}
        self.status: dict = {}
        self._over: dict = {}
        self._nodata: dict = {}
        self._last: dict = {}

    async def async_load(self) -> None:
        self.data = await self.store.async_load() or {}

    def _target(self, t, now):
        mp = t.get("map") or {}
        m = now.hour * 60 + now.minute
        pts = sorted(mp.get(_day(now)) or [], key=lambda p: p["t"])
        cur = None
        for p in pts:
            if p["t"] <= m:
                cur = p
        if cur is None:
            prev = sorted(mp.get(_day(now - timedelta(days=1))) or [], key=lambda p: p["t"])
            cur = prev[-1] if prev else None
        return float(cur["v"]) if cur else None

    async def _switch(self, plug, on, force=False):
        st = self.hass.states.get(plug)
        if st is None or st.state == ("on" if on else "off"):
            return
        now = dt_util.utcnow()
        last = self._last.get(plug)
        if not force and last and (now - last).total_seconds() < MIN_SWITCH:
            return
        self._last[plug] = now
        await self.hass.services.async_call(
            "homeassistant", "turn_on" if on else "turn_off", {"entity_id": plug}, blocking=False
        )

    async def _alarm(self, tid, name, msg, now):
        if msg:
            if tid not in self.alarms:
                self.alarms[tid] = {"k": _day(now), "t": now.hour * 60 + now.minute, "msg": msg}
                await self.hass.services.async_call(
                    "persistent_notification", "create",
                    {"title": "Fűtés ütemező", "message": f"{name}: {msg}", "notification_id": f"{DOMAIN}_{tid}"},
                    blocking=False,
                )
        elif tid in self.alarms:
            del self.alarms[tid]
            await self.hass.services.async_call(
                "persistent_notification", "dismiss", {"notification_id": f"{DOMAIN}_{tid}"}, blocking=False
            )

    def live(self) -> dict:
        """Állapot a pillanatnyi mért értékekkel és konnektor-állapottal."""
        out = {}
        now = dt_util.now()
        for t in self.data.get("thermos", []):
            tid = t.get("id")
            plug = (t.get("plug") or {}).get("id")
            sens = (t.get("sensor") or {}).get("id")
            if not (tid and plug and sens):
                continue
            ps = self.hass.states.get(plug)
            ss = self.hass.states.get(sens)
            try:
                temp = float(ss.state) if ss is not None and ss.state not in ("unknown", "unavailable", "") else None
            except ValueError:
                temp = None
            out[tid] = {
                "temp": temp, "target": self._target(t, now), "plug": plug, "sens": sens,
                "on": bool(ps and ps.state == "on"), "alarm": tid in self.alarms,
            }
        return out

    async def tick(self, _now=None, force: bool = False) -> None:
        d = self.data
        now = dt_util.now()
        off = bool(d.get("off"))
        valid = set()
        for t in list(d.get("thermos", [])):
            tid = t.get("id")
            plug = (t.get("plug") or {}).get("id")
            sens = (t.get("sensor") or {}).get("id")
            if not (tid and plug and sens):
                continue
            valid.add(tid)
            try:
                await self._tick_one(t, tid, plug, sens, off, now, force)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Hiba a(z) %s szabályozásában", t.get("name"))
        for tid in list(self.alarms):
            if tid not in valid:
                await self._alarm(tid, "", None, now)
        for tid in list(self.status):
            if tid not in valid:
                del self.status[tid]

    async def _tick_one(self, t, tid, plug, sens, off, now, force=False):
        p = t.get("prot") or {}
        max_over = float(p.get("max", 2))
        over_min = float(p.get("min", 20))
        stale = float(p.get("stale", 180))
        target = self._target(t, now)
        st = self.hass.states.get(sens)
        temp = None
        if st is not None and st.state not in ("unknown", "unavailable", ""):
            try:
                temp = float(st.state)
            except ValueError:
                temp = None
        age = None
        if st is not None:
            ref = getattr(st, "last_reported", None) or st.last_updated
            age = (dt_util.utcnow() - ref).total_seconds() / 60
        alarm = None
        on = None  # None: nincs változtatás, True: be, False: ki
        if off:
            on = False
        elif temp is None or age is None or age > stale:
            on = False
            since = self._nodata.setdefault(tid, now)
            if age is not None and age > stale or (now - since).total_seconds() / 60 >= NODATA_ALARM:
                alarm = "Nincs friss adat a hőmérőtől, a konnektor leállítva"
        else:
            self._nodata.pop(tid, None)
            if target is None:
                on = False
            else:
                if temp > target + max_over:
                    o = self._over.get(tid)
                    if o is None:
                        self._over[tid] = {"since": now, "ref": temp}
                    elif (now - o["since"]).total_seconds() / 60 >= over_min:
                        if temp > o["ref"] - 0.1:  # nem hűl: valami nem működik
                            alarm = "A szoba hőmérséklete a megengedett fölött van, a konnektor leállítva"
                            on = False
                        else:  # hűl: normális lecsengés
                            self._over[tid] = {"since": now, "ref": temp}
                else:
                    self._over.pop(tid, None)
                if alarm is None:
                    if temp <= target - TOL:
                        on = True
                    elif temp >= target + TOL:
                        on = False
        await self._alarm(tid, t.get("name", ""), alarm, now)
        if on is not None:
            await self._switch(plug, on, force=force or not on)
        ps = self.hass.states.get(plug)
        self.status[tid] = {
            "temp": temp, "target": target, "plug": plug, "sens": sens,
            "on": bool(ps and ps.state == "on"), "alarm": bool(alarm),
        }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get"})
@websocket_api.async_response
async def ws_get(hass, connection, msg):
    c = hass.data[DOMAIN]
    connection.send_result(msg["id"], {"data": c.data or None, "alarms": c.alarms, "status": c.live()})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/status"})
@websocket_api.async_response
async def ws_status(hass, connection, msg):
    c = hass.data[DOMAIN]
    connection.send_result(msg["id"], {"alarms": c.alarms, "status": c.live()})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/set", vol.Required("data"): dict})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set(hass, connection, msg):
    c = hass.data[DOMAIN]
    c.data = msg["data"]
    await c.store.async_save(c.data)
    await c.tick(force=True)
    connection.send_result(msg["id"], {"ok": True})


def _ver() -> tuple[str, str]:
    base = Path(__file__).parent
    mt = str(int(max(p.stat().st_mtime for p in (base / "frontend").iterdir())))
    ver = json.loads((base / "manifest.json").read_text(encoding="utf-8")).get("version", "?")
    return mt, ver


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    c = Controller(hass)
    await c.async_load()
    hass.data[DOMAIN] = c
    mt, ver = await hass.async_add_executor_job(_ver)
    if not hass.data.get(f"{DOMAIN}_static"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(URL, str(Path(__file__).parent / "frontend"), False)]
        )
        websocket_api.async_register_command(hass, ws_get)
        websocket_api.async_register_command(hass, ws_set)
        websocket_api.async_register_command(hass, ws_status)
        hass.data[f"{DOMAIN}_static"] = True
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL,
        webcomponent_name="futes-panel",
        sidebar_title="Fűtés",
        sidebar_icon="mdi:radiator",
        module_url=f"{URL}/panel.js?v={mt}&r={ver}",
        embed_iframe=False,
        require_admin=False,
    )
    entry.async_on_unload(async_track_time_interval(hass, c.tick, timedelta(minutes=1)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL)
    hass.data.pop(DOMAIN, None)
    return True
