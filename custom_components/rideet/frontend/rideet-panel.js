import { MaintenanceView } from "./maintenance.js?v=0.4.0b2";
import { TripExplorer, explorerMarkup, recordMarkup, windowForRide, mapLabel } from "./trip-explorer.js?v=0.4.0b2";
import { dateWindow, splitSegments } from "./map-utils.js?v=0.4.0b2";
import { batteryStatus } from "./battery-utils.js";

let leafletPromise;
function loadLeaflet() {
  if (!leafletPromise) {
    leafletPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "/rideet-static/vendor/leaflet.js";
      script.onload = () => resolve(window.L.noConflict());
      script.onerror = () => { leafletPromise = undefined; script.remove(); reject(new Error("Map library could not load. Refresh this page.")); };
      document.head.append(script);
    });
  }
  return leafletPromise;
}

class RideetPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._vehicles = [];
    this._trail = [];
    this._points = [];
    this._request = 0;
    this._selected = "";
  }

  set hass(value) {
    this._hass = value;
    if (this.isConnected && !this._started) this._start();
  }

  connectedCallback() {
    if (this._hass && !this._started) this._start();
    this._timer = setInterval(() => this._load(false), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._explorer?.reset();
    this._maintenance?.reset();
    this._rideWindow = null;
    this._request++;
    this._observer?.disconnect();
    this._map?.remove();
    this._map = null;
    this._started = false;
  }

  get _zone() { return this._hass?.config?.time_zone || Intl.DateTimeFormat().resolvedOptions().timeZone; }
  get _vehicle() { return this._vehicles.find(v => this._key(v) === this._selected); }
  _key(v) { return `${v.entry_id}:${v.vehicle_id}`; }
  _homeCenter() {
    const home = this._hass?.states?.["zone.home"]?.attributes;
    return home && Number.isFinite(home.latitude) && Number.isFinite(home.longitude) ? [home.latitude, home.longitude] : [20, 0];
  }
  $(id) { return this.shadowRoot.getElementById(id); }

  async _start() {
    this._started = true;
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="/rideet-static/vendor/leaflet.css">
      <link rel="stylesheet" href="/rideet-static/rideet-panel.css?v=0.4.0b2">
      <header><button id="menu" class="menu" aria-label="Open sidebar">☰</button><img src="/rideet-static/brand/icon.png" alt="Rideet"><div><h1>Rideet</h1><p>Your bikes, rides and performance</p></div><button id="refresh" class="secondary">Refresh</button></header>
      <main>
        <div id="error" class="notice error" role="alert" hidden></div>
        <div id="empty" class="notice" hidden>No Rideet vehicles are available to this Home Assistant user. Check the integration and tracker permissions.</div>
        <section class="summary"><div><span class="eyebrow">VEHICLE LOCATION</span><h2 id="name">Loading vehicles…</h2><span id="status" class="pill">—</span></div><div id="battery-card" class="battery-summary neutral" role="group" aria-label="Vehicle battery voltage"><span class="eyebrow">VEHICLE BATTERY</span><div class="battery-reading"><strong id="location-battery">—</strong><span id="location-battery-status" class="battery-pill">Unknown</span></div><small id="location-battery-time">No voltage reported</small></div><div><span class="eyebrow">LAST GPS FIX</span><strong id="fix">—</strong><small id="checked">Waiting for data</small></div></section>
        <nav class="sections" aria-label="Rideet views">
          <div class="switcher"><button id="to-map" aria-pressed="true">Location</button><button id="to-rides" aria-pressed="false">Trips &amp; records <span id="trip-count"></span></button><button id="to-maintenance" aria-pressed="false">Maintenance</button></div>
          <select id="vehicle" aria-label="Vehicle"></select>
        </nav>
        <div id="location-view">
        <div class="ride-filter" id="ride-filter" hidden><strong id="filter-title"></strong><button class="secondary" id="back-to-trip">Back to trip</button><button class="secondary" id="clear-trip">Clear filter</button></div>
        <section class="toolbar" aria-label="Map filters">
          <label>History<select id="range" aria-label="History range"><option value="24">Last 24 hours</option><option value="168">Last 7 days</option><option value="720">Last 30 days</option><option value="day">Choose a day</option></select></label>
          <label>Day<input id="day" type="date" aria-label="History day"></label>
          <button id="fit" class="secondary">Fit route</button><button id="current" class="secondary">Current location</button>
        </section>
        <div class="layout"><section class="map-card" aria-label="Vehicle location map"><div id="map"></div><div class="map-caption"><span class="current-label"><span class="dot current"></span> Current position</span> <span class="dot history" id="trail-dot"></span><span id="trail-label" aria-live="polite">Filtered trail</span><label class="raw"><input type="checkbox" id="raw">Show raw GPS</label></div><div id="map-status" class="map-status" hidden></div></section>
          <aside><div class="history-heading"><div><span class="eyebrow">LOCATION HISTORY</span><h2>Recorded positions</h2></div><span id="count" class="count">0</span></div><p id="history-note" class="hint">Loading history…</p><div class="scrubber"><label for="timeline">Explore the timeline</label><input id="timeline" type="range" min="0" max="0" value="0" disabled><output id="selected-time">—</output></div><div id="positions" class="positions" aria-label="Recorded positions"></div></aside></div>
        <p id="retention" class="footnote"></p>
        </div>
        <section class="performance" id="rides-view" aria-label="Vehicle performance and trips" hidden>
          <div class="section-heading"><div><span class="eyebrow">ALL TIME</span><h2>Personal records</h2></div><small id="telemetry-checked"></small></div>
          <p id="performance-note" class="hint">Waiting for cloud summaries…</p>
          <div class="records">${recordMarkup}</div>
          ${explorerMarkup}
          <p id="tracker-contact" class="footnote"></p>
        </section>
        <section id="maintenance-view" aria-label="Vehicle maintenance" hidden></section>
      </main>`;
    this._explorer = new TripExplorer(this);
    this._maintenance = new MaintenanceView(this);
    this.$("to-maintenance").onclick = () => this.view("maintenance");
    this._view = "map";
    this.$("to-map").onclick = () => this.view("map");
    this.$("to-rides").onclick = () => {
      this.view("rides");
      if (this._rideWindow) { this.clearRide(); this._history(true); }
    };
    this.$("back-to-trip").onclick = () => {
      this.view("rides");
      const target = this._returnTarget?.isConnected ? this._returnTarget : this.$("ride-focus");
      this.clearRide();
      this._history(true);
      target.focus({preventScroll:true});
      target.scrollIntoView({block:"nearest"});
    };
    this.$("clear-trip").onclick = () => { this.clearRide(); this._history(true); };
    const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {timeZone: this._zone, year: "numeric", month: "2-digit", day: "2-digit"}).formatToParts(new Date()).map(p => [p.type, p.value]));
    this.$("day").value = `${parts.year}-${parts.month}-${parts.day}`;
    this.$("menu").onclick = () => this.dispatchEvent(new Event("hass-toggle-menu", { bubbles: true, composed: true }));
    this.$("vehicle").onchange = () => { this.clearRide(); this._selected = this.$("vehicle").value; this._signature = null; this._updateSummary(); this._history(true); };
    this.$("range").onchange = () => { this.clearRide(); this._history(true); };
    this.$("day").onchange = () => { this.clearRide(); this.$("range").value = "day"; this._history(true); };
    this.$("refresh").onclick = () => this._load(true);
    this.$("raw").onchange = () => {
      this._draw(true);
      this._selectPoint(Number(this.$("timeline").value), false);
    };
    this.$("fit").onclick = () => this._fit();
    this.$("current").onclick = () => { const p = this._vehicle?.position; if (p && this._map) this._map.setView([p.latitude, p.longitude], 16); };
    this.$("timeline").oninput = () => this._selectPoint(Number(this.$("timeline").value), true);
    try {
      this._L = await loadLeaflet();
      if (!this.isConnected) return;
      this._map = this._L.map(this.$("map"), { zoomControl: true }).setView(this._homeCenter(), 3);
      const tiles = this._L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors' });
      let tileError = false;
      tiles.on("tileerror", () => { tileError = true; this.$("map-status").textContent = "Base map tiles are unavailable. GPS points are still shown."; this.$("map-status").hidden = false; });
      tiles.on("load", () => { if (!tileError) this.$("map-status").hidden = true; });
      tiles.addTo(this._map);
      this._layers = this._L.layerGroup().addTo(this._map);
      this._observer = new ResizeObserver(() => this._map?.invalidateSize());
      this._observer.observe(this.$("map"));
      await this._load(true);
    } catch (error) { this._error(error.message || "Could not load the map. Refresh this page."); }
  }

  _error(message) {
    if (!this.$("error")) return;
    this.$("error").textContent = message;
    this.$("error").hidden = !message;
  }

  _format(iso) {
    if (!iso || !Number.isFinite(Date.parse(iso))) return "Time not reported";
    return new Intl.DateTimeFormat(this._hass?.locale?.language || undefined, { timeZone: this._zone, dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
  }

  async _load(force) {
    if (!this._hass || this._loading) return;
    this._loading = true;
    this.$("refresh").disabled = true;
    try {
      const { vehicles } = await this._hass.callWS({ type: "rideet/vehicles" });
      if (!this.isConnected) return;
      this._vehicles = vehicles;
      const select = this.$("vehicle");
      select.replaceChildren(...vehicles.map(v => { const option = document.createElement("option"); option.value = this._key(v); option.textContent = v.name; return option; }));
      if (!vehicles.some(v => this._key(v) === this._selected)) {
        this.clearRide();
        this._selected = vehicles.length ? this._key(vehicles[0]) : "";
      }
      select.hidden = vehicles.length <= 1;
      select.value = this._selected;
      this.$("empty").hidden = vehicles.length > 0;
      this._updateSummary(force);
      this._error("");
      const signature = JSON.stringify([this._selected, this._vehicle?.name, this._vehicle?.position, this._vehicle?.history_count]);
      if (force || signature !== this._signature) {
        const first = !this._signature;
        this._signature = signature;
        await this._history(first || force);
      }
    } catch (error) { this._error(error.message || "Could not load Rideet locations. Try Refresh."); }
    finally { this._loading = false; if (this.$("refresh")) this.$("refresh").disabled = false; }
  }

  view(view) {
    this._view = view;
    const rides = view === "rides";
    this.$("location-view").hidden = view !== "map";
    this.$("maintenance-view").hidden = view !== "maintenance";
    this.$("to-maintenance").setAttribute("aria-pressed",String(view === "maintenance"));
    this._maintenance.sync(true);
    this.$("rides-view").hidden = !rides;
    this.$("to-map").setAttribute("aria-pressed",String(view === "map"));
    this.$("to-rides").setAttribute("aria-pressed",String(rides));
    if (rides) this._explorer.sync();
    else this._map?.invalidateSize();
  }

  clearRide() {
    this._returnTarget = null;
    this._rideWindow = null;
    this.$("ride-filter").hidden = true;
    this.$("range").disabled = this.$("day").disabled = false;
    this.$("current").disabled = false;
  }

  showRideMap(ride, returnTarget = null) {
    const interval = windowForRide(ride);
    if (!interval || !mapLabel(ride)) return;
    this._returnTarget = returnTarget;
    this._rideWindow = interval;
    this.$("ride-filter").hidden = false;
    this.$("filter-title").textContent = ride.title + " · " + interval.map(t => this._format(t)).join(" — ");
    this.$("range").disabled = this.$("day").disabled = true;
    this.$("current").disabled = true;
    this.view("map");
    this.$("ride-filter").scrollIntoView({block:"start"});
    this._points = [];
    this._draw(false);
    this._history(true);
  }

  _updateSummary(force = false) {
    const v = this._vehicle;
    this._renderPerformance();
    this._explorer.sync(force);
    this._maintenance.sync(force);
    this._renderBattery();
    const p = v?.position;
    this.$("name").textContent = v?.name || "No vehicles";
    this.$("fix").textContent = this._format(p?.location_time);
    this.$("checked").textContent = p?.cloud_checked_at ? `Cloud checked ${this._format(p.cloud_checked_at)}` : "No cloud check available";
    const state = v && this._hass.states?.[v.entity_id]?.state;
    const status = !v ? "—" : !v.available ? "Cloud unavailable" : !p ? "Waiting for GPS" : state === "home" ? "Home" : !state || state === "not_home" || state === "unavailable" || state === "unknown" ? "Last known location" : state;
    this.$("status").textContent = status;
    this.$("status").className = `pill ${!v?.available ? "warning" : ""}`;
    this.$("retention").textContent = v ? `History is kept for ${v.history_days} days, up to 50,000 fixes per vehicle. Only reported GPS points are available; gaps are not a continuous route. Base map: OpenStreetMap.` : "";
  }

  _renderBattery() {
    const v = this._vehicle;
    const data = v?.telemetry || {};
    const reading = data.battery;
    const status = batteryStatus(reading, v?.battery_thresholds, data.battery_status || "unavailable");
    const voltage = Number.isFinite(reading?.voltage) ? `${new Intl.NumberFormat(this._hass?.locale?.language, {minimumFractionDigits: 1, maximumFractionDigits: 2}).format(reading.voltage)} V` : "—";
    this.$("location-battery").textContent = voltage;
    this.$("location-battery-status").textContent = status.label;
    this.$("battery-card").className = `battery-summary ${status.tone}`;
    this.$("location-battery-time").textContent = reading?.measured_at ? `Measured ${this._format(reading.measured_at)}` : "No dated voltage reported";
    const thresholds = v?.battery_thresholds || {red_below: 12.0, green_from: 12.6};
    this.$("battery-card").title = `Red below ${thresholds.red_below} V · Yellow below ${thresholds.green_from} V · Green from ${thresholds.green_from} V. Adjust in Rideet integration settings. Voltage is a guide for 12 V lead-acid batteries; charging and battery type affect the reading. Samples older than 24 hours are grey.`;
  }

  _renderPerformance() {
    const v = this._vehicle;
    const data = v?.telemetry || {};
    const summary = data.trips || {};
    const ok = data.trips_status === "ok";
    const value = (id, number, unit = "", digits = 0) => {
      this.$(id).textContent = Number.isFinite(number) ? `${new Intl.NumberFormat(this._hass?.locale?.language, {maximumFractionDigits: digits}).format(number)}${unit ? " " + unit : ""}` : "—";
    };
    value("top-speed", summary.top_speed_kmh, "km/h");
    value("max-lean", summary.max_lean_degrees, "°");
    value("max-accel", summary.max_acceleration_g, "g", 2);
    value("max-braking", summary.max_braking_g, "g", 2);
    value("trip-count", summary.trip_count);
    this.$("telemetry-checked").textContent = data.trips_checked_at ? `Cloud checked ${this._format(data.trips_checked_at)}` : "";
    const note = this.$("performance-note");
    if (!v) note.textContent = "Select a vehicle to see its rides.";
    else if (!data.trips_status) note.textContent = "Waiting for cloud summaries…";
    else if (data.trips_status === "restricted") note.textContent = "Rideet restricted access to trip summaries. Check your account features. Any values shown are from the last successful check.";
    else if (!ok) note.textContent = "Trip summaries are unavailable. Any values shown are from the last successful check.";
    else if (!summary.session_count) note.textContent = "No cloud sessions matched this bike. If the Rideet app shows rides, check the integration diagnostics.";
    else if (!summary.performance_session_count) note.textContent = "No sessions qualify for performance records. Check the excluded and unclassified counts in the integration diagnostics.";
    else {
      const maxima = [summary.top_speed_kmh, summary.max_lean_degrees, summary.max_acceleration_g, summary.max_braking_g];
      const count = maxima.filter(Number.isFinite).length;
      note.textContent = count
        ? `${summary.performance_session_count.toLocaleString()} of ${summary.session_count.toLocaleString()} sessions qualify for records. ${count} of 4 measurements available.`
        : "Sessions matched this bike, but Rideet supplied no usable performance values. Check the enabled features and ride sync in the Rideet app.";
    }
    this.$("tracker-contact").textContent = v?.tracker_last_contact ? `Tracker last contacted Rideet ${this._format(v.tracker_last_contact)}. Battery readings and performance values are historical, not live measurements.` : "Battery readings and performance values are historical, not live measurements.";
  }

  async _history(fit) {
    const request = ++this._request;
    const v = this._vehicle;
    if (!v) { this._points = []; this._draw(fit); this._renderTimeline(0, false); return; }
    this.$("history-note").textContent = "Loading history…";
    try {
      const [start, end] = this._rideWindow || dateWindow(this.$("range").value, this.$("day").value, this._zone);
      const result = await this._hass.callWS({ type: "rideet/history", entry_id: v.entry_id, vehicle_id: v.vehicle_id, start, end, limit: 5000 });
      if (request !== this._request || !this.isConnected) return;
      this._points = result.points;
      this._draw(fit);
      this._renderTimeline(result.total, result.sampled);
      this._error("");
    } catch (error) {
      if (request !== this._request) return;
      this._points = [];
      this._draw(fit);
      this._renderTimeline(0, false);
      this._error(error.message || "Could not load location history. Try Refresh.");
    }
  }

  _draw(fit) {
    if (!this._map) return;
    this._layers.clearLayers();
    this._selectedMarker = null;
    const raw = this.$("raw").checked;
    const segments = splitSegments(this._points, !raw);
    this._trail = segments.flat();
    const count = this._points.length;
    this.$("trail-label").textContent = raw
      ? `Raw GPS · ${count} fixes`
      : `Filtered · ${this._trail.length} of ${count} fixes`;
    const color = raw ? "#8046cc" : "#f06437";
    this.$("trail-dot").style.backgroundColor = color;
    for (const segment of segments) {
      if (segment.length > 1) {
        this._L.polyline(segment.map(p => [p[0], p[1]]), {
          color, weight: raw ? 2 : 4, opacity: 0.85, interactive: false,
        }).addTo(this._layers);
      }
      // Raw mode exposes every displayed fix, including those along a line.
      for (const p of raw ? segment : [segment[0], segment.at(-1)]) {
        this._L.circleMarker([p[0], p[1]], {
          radius: raw ? 4 : 3, color, weight: 1, fillOpacity: 1, interactive: false,
        }).addTo(this._layers);
      }
    }
    const p = !this._rideWindow && this._vehicle?.position;
    if (p) {
      const label = document.createElement("div");
      label.textContent = `${this._vehicle.name} · ${this._format(p.location_time)}`;
      this._L.circleMarker([p.latitude, p.longitude], {radius: 9, color: "#fff", weight: 3, fillColor: "#df3541", fillOpacity: 1}).bindPopup(label).addTo(this._layers);
    }
    if (fit) this._fit();
  }

  _fit() {
    if (!this._map) return;
    const points = this._trail.map(p => [p[0], p[1]]);
    const p = this._vehicle?.position;
    if (!points.length) {
      const last = this._points.at(-1);
      if (last) points.push([last[0], last[1]]);
      else if (p && !this._rideWindow) points.push([p.latitude, p.longitude]);
    }
    if (points.length) this._map.fitBounds(this._L.latLngBounds(points), {padding: [30, 30], maxZoom: 16});
    else this._map.setView(this._homeCenter(), 3);
  }

  _renderTimeline(total, sampled) {
    const points = this._points;
    this.$("count").textContent = total.toLocaleString();
    this.$("history-note").textContent = !total ? (this._rideWindow ? "No saved GPS fixes for this trip. Older rides can fall outside the local history window." : "No dated GPS fixes in this period. Try another day or wait for Rideet to report a location.") : sampled ? `Showing ${points.length.toLocaleString()} representative points from ${total.toLocaleString()} fixes. Choose a shorter period for more detail.` : `${total.toLocaleString()} reported fixes · ${this._zone}`;
    const slider = this.$("timeline");
    slider.max = Math.max(0, points.length - 1);
    slider.value = points.length - 1;
    slider.disabled = !points.length;
    const list = this.$("positions");
    list.replaceChildren();
    const start = Math.max(0, points.length - 100);
    for (let i = points.length - 1; i >= start; i--) {
      const p = points[i];
      const button = document.createElement("button");
      button.className = "position";
      const time = document.createElement("strong"); time.textContent = this._format(p[2]);
      const coords = document.createElement("small"); coords.textContent = `${p[0].toFixed(5)}, ${p[1].toFixed(5)}`;
      button.append(time, coords);
      button.onclick = () => { slider.value = i; this._selectPoint(i, true); };
      list.append(button);
    }
    if (points.length > 100) { const note = document.createElement("p"); note.className = "hint"; note.textContent = "Latest 100 positions listed. Use the timeline to explore earlier points."; list.append(note); }
    this._selectPoint(points.length - 1, false);
  }

  _selectPoint(index, pan) {
    const p = this._points[index];
    this.$("selected-time").textContent = p ? this._format(p[2]) : "No positions to explore";
    if (this._selectedMarker) this._layers.removeLayer(this._selectedMarker);
    if (!p || !this._map || (!pan && this._trail.length)) return;
    if (!pan && !this._rideWindow && this._vehicle?.position?.location_time === p[2]) return;
    const label = document.createElement("div"); label.textContent = this._format(p[2]);
    this._selectedMarker = this._L.circleMarker([p[0], p[1]], {radius: 7, color: "#fff", weight: 2, fillColor: "#287ec2", fillOpacity: 1}).bindPopup(label).addTo(this._layers);
    if (!pan) return;
    this._map.panTo([p[0], p[1]]);
    this._selectedMarker.openPopup();
  }
}

if (!customElements.get("rideet-panel")) customElements.define("rideet-panel", RideetPanel);
