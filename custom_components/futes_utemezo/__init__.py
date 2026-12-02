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
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
URL = "/futes_utemezo_static"
PANEL = "futes"
TOL = 0.3          # hiszterézis (°C)
MIN_SWITCH = 180   # két be/ki kapcsolás között legalább ennyi másodperc (leállításra nem vonatkozik)
NODATA_ALARM = 10  # "nem elérhető" állapot ennyi perc után számít hibának
BAD = ("unknown", "unavailable", "")


def _day(d):
    return d.strftime("%Y-%m-%d")


def _plug_ids(t):
    """Egy hőmérőhöz több konnektor is tartozhat (régi adatban: egy 'plug')."""
    ps = t.get("plugs")
    if ps is None and t.get("plug"):
        ps = [t["plug"]]
    return [p["id"] for p in (ps or []) if p.get("id")]


class Controller:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = Store(hass, 1, DOMAIN)
        self.state_store = Store(hass, 1, f"{DOMAIN}_state")
        self.data: dict = {}
        self.alarms: dict = {}    # tid -> {k, t, msg}
        self.latched: dict = {}   # kézzel törlendő hibák (túlmelegedés + fogyasztás)
        self.cond: dict = {}      # tid -> {state, msgs} az utolsó kiértékelésből
        self._over: dict = {}
        self._nodata: dict = {}
        self._last: dict = {}
        self._pw: dict = {}

    async def async_load(self) -> None:
        self.data = await self.store.async_load() or {}
        st = await self.state_store.async_load() or {}
        self.latched = st.get("latched", {})
        self.alarms.update(self.latched)

    async def _save_state(self) -> None:
        await self.state_store.async_save({"latched": self.latched})

    # ---- segédek -------------------------------------------------------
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

    def _num(self, eid):
        st = self.hass.states.get(eid) if eid else None
        if st is None or st.state in BAD:
            return None
        try:
            v = float(st.state)
        except ValueError:
            return None
        if st.attributes.get("unit_of_measurement") == "kW":
            v *= 1000
        return v

    def _power_entity(self, plug):
        """A konnektor eszközéhez tartozó teljesítménymérő (W) entitás, ha van."""
        if plug in self._pw:
            return self._pw[plug]
        res = None
        try:
            reg = er.async_get(self.hass)
            ent = reg.async_get(plug)
            if ent and ent.device_id:
                for e in er.async_entries_for_device(reg, ent.device_id):
                    if e.domain == "sensor" and (e.device_class or e.original_device_class) == "power":
                        res = e.entity_id
                        break
        except Exception:  # noqa: BLE001
            res = None
        if res:
            self._pw[plug] = res
        return res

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

    # ---- állapot a felületnek ------------------------------------------
    def live(self) -> dict:
        out = {}
        now = dt_util.now()
        for t in self.data.get("thermos", []):
            tid = t.get("id")
            plugs = _plug_ids(t)
            sens = (t.get("sensor") or {}).get("id")
            if not (tid and plugs and sens):
                continue
            pl = []
            for pid in plugs:
                s = self.hass.states.get(pid)
                pl.append({
                    "id": pid, "on": bool(s and s.state == "on"),
                    "avail": s is not None and s.state != "unavailable",
                    "power": self._num(self._power_entity(pid)),
                })
            c = self.cond.get(tid, {"state": "idle", "msgs": ["Indul…"]})
            out[tid] = {
                "temp": self._num(sens), "target": self._target(t, now), "sens": sens, "plugs": pl,
                "on": any(x["on"] for x in pl), "state": c["state"], "msgs": c["msgs"],
                "alarm": tid in self.alarms, "latched": tid in self.latched,
            }
        return out

    # ---- szabályozás ---------------------------------------------------
    async def tick(self, _now=None, force: bool = False) -> None:
        d = self.data
        now = dt_util.now()
        off = bool(d.get("off"))
        valid = set()
        for t in list(d.get("thermos", [])):
            tid = t.get("id")
            plugs = _plug_ids(t)
            sens = (t.get("sensor") or {}).get("id")
            if not (tid and plugs and sens):
                continue
            valid.add(tid)
            try:
                await self._tick_one(t, tid, plugs, sens, off, now, force)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Hiba a(z) %s szabályozásában", t.get("name"))
        for tid in list(self.alarms):
            if tid not in valid:
                self.latched.pop(tid, None)
                await self._alarm(tid, "", None, now)
        for tid in list(self.cond):
            if tid not in valid:
                del self.cond[tid]

    async def reset(self, tid) -> None:
        self.latched.pop(tid, None)
        self._over.pop(tid, None)
        await self._alarm(tid, "", None, dt_util.now())
        await self._save_state()
        await self.tick(force=True)

    async def _tick_one(self, t, tid, plugs, sens, off, now, force=False):
        p = t.get("prot") or {}
        max_over = float(p.get("max", 1.0))
        over_min = float(p.get("min", 20))
        stale = float(p.get("stale", 60))
        pw_min = float(p.get("pw", 5))
        name = t.get("name", "")
        target = self._target(t, now)
        st = self.hass.states.get(sens)
        temp = self._num(sens)
        age = None
        if st is not None:
            ref = getattr(st, "last_reported", None) or st.last_updated
            age = (dt_util.utcnow() - ref).total_seconds() / 60
        plug_st = {pid: self.hass.states.get(pid) for pid in plugs}
        faults: list[str] = []
        msgs: list[str] = []
        state = "ok"
        on = None  # None: nincs változtatás, True: be, False: ki

        if tid in self.latched:
            faults = [self.latched[tid]["msg"]]
            msgs = [faults[0] + " – a vezérlés leállítva, a hibát kézzel kell törölni"]
            on = False
        elif off:
            on, state = False, "idle"
            msgs = ["A „Minden fűtés ki” gomb aktív, a vezérlés szünetel"]
        else:
            nodata = temp is None or age is None or age > stale
            if nodata:
                on = False
                since = self._nodata.setdefault(tid, now)
                if age is not None and age > stale:
                    faults.append(f"A hőmérő {int(age)} perce nem küldött adatot")
                elif (now - since).total_seconds() / 60 >= NODATA_ALARM:
                    faults.append("A hőmérő nem elérhető")
            else:
                self._nodata.pop(tid, None)
            gone = [pid for pid, s in plug_st.items() if s is None or s.state == "unavailable"]
            if gone:
                faults.append("Konnektor nem elérhető: " + ", ".join(gone))
            # hiba: a hőmérséklet a határ fölött van, a konnektor be van kapcsolva és fogyaszt
            if not nodata and target is not None and temp > target + max_over:
                heating = False
                for pid, s in plug_st.items():
                    if s is not None and s.state == "on":
                        pw = self._num(self._power_entity(pid))
                        if pw is None or pw >= pw_min:
                            heating = True
                if heating:
                    since = self._over.setdefault(tid, now)
                    if (now - since).total_seconds() / 60 >= over_min:
                        msg = "A szoba hőmérséklete a határ fölött van, és a bekapcsolt konnektor fogyaszt"
                        self.latched[tid] = {"k": _day(now), "t": now.hour * 60 + now.minute, "msg": msg}
                        await self._save_state()
                        faults = [msg]
                        msgs = [msg + " – a vezérlés leállítva, a hibát kézzel kell törölni"]
                        on = False
                else:
                    self._over.pop(tid, None)  # kikapcsolt konnektor mellett a magas hőfok nem hiba
            else:
                self._over.pop(tid, None)
            if not faults:
                if target is None:
                    on, state = False, "idle"
                    msgs = ["Nincs séma erre az időre, a konnektor ki van kapcsolva"]
                elif temp <= target - TOL:
                    on = True
                elif temp >= target + TOL:
                    on = False

        if faults:
            state = "error"
            if not msgs:
                msgs = list(faults)
            on = False
        await self._alarm(tid, name, faults[0] if faults else None, now)
        if on is not None:
            for pid in plugs:
                await self._switch(pid, on, force=force or not on)
        if state == "ok" and any(self._power_entity(pid) is None for pid in plugs):
            state = "warn"
            msgs.append("Nem található teljesítménymérő a konnektorhoz: a túlmelegedés-védelem csak a kapcsolóállapotot figyeli")
        self.cond[tid] = {"state": state, "msgs": msgs}


# ---- websocket ---------------------------------------------------------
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


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/reset", vol.Required("thermo"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_reset(hass, connection, msg):
    await hass.data[DOMAIN].reset(msg["thermo"])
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
        for cmd in (ws_get, ws_status, ws_set, ws_reset):
            websocket_api.async_register_command(hass, cmd)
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
    entry.async_on_unload(async_call_later(hass, 30, c.tick))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL)
    hass.data.pop(DOMAIN, None)
    return True
