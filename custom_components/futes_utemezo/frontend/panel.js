// Fűtés ütemező – HA panel: betölti a szerkesztőt, és hidat ad a HA-hoz (hass.callWS, entitások)
class FutesPanel extends HTMLElement {
  connectedCallback() {
    if (this._f) return;
    this.style.cssText = "display:block;height:100%;";
    const f = document.createElement("iframe");
    const q = new URL(import.meta.url).searchParams;
    f.src = "/futes_utemezo_static/index.html?v=" + (q.get("v") || Date.now()) + "&r=" + (q.get("r") || "");
    f.style.cssText = "border:0;width:100%;height:100%;display:block;";
    this.appendChild(f);
    this._f = f;
    this._on = async (e) => {
      if (e.source !== f.contentWindow || e.origin !== location.origin || !e.data || !e.data.futes) return;
      const { id, cmd, payload } = e.data;
      const r = { futes: 1, id, ok: true };
      try {
        if (!this._hass) throw new Error("A Home Assistant még nem kész");
        if (cmd === "ws") r.result = await this._hass.callWS(payload);
        else if (cmd === "entities")
          r.result = Object.values(this._hass.states)
            .filter((s) => /^(sensor|switch|light|input_boolean)\./.test(s.entity_id))
            .map((s) => ({ id: s.entity_id, name: s.attributes.friendly_name || s.entity_id, cls: s.attributes.device_class || "" }));
        else throw new Error("ismeretlen parancs");
      } catch (err) { r.ok = false; r.error = String((err && err.message) || err); }
      f.contentWindow.postMessage(r, location.origin);
    };
    window.addEventListener("message", this._on);
  }
  disconnectedCallback() {
    window.removeEventListener("message", this._on);
    this.innerHTML = "";
    this._f = null;
  }
  set hass(h) { this._hass = h; }
  set narrow(v) {}
  set panel(v) {}
  set route(v) {}
}
customElements.define("futes-panel", FutesPanel);
