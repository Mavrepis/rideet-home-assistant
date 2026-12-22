import test from "node:test";
import assert from "node:assert/strict";

// Exercise the registered handler, layer replacement and bounds together.
let Panel;
globalThis.HTMLElement = class {
  attachShadow() {
    const elements = new Map();
    this.shadowRoot = {getElementById(id) {
      if (!elements.has(id)) elements.set(id, {style: {}});
      return elements.get(id);
    }};
  }
};
globalThis.customElements = {get() {}, define(name, klass) { Panel = klass; }};
globalThis.document = {
  createElement: () => ({}),
  head: {append(script) { script.onerror(); }},
};
await import("../custom_components/rideet/frontend/rideet-panel.js");

test("raw GPS redraws all fixes and restores filtered bounds when unchecked", async () => {
  const panel = new Panel();
  await panel._start(); // Static markup and handlers, without loading map tiles.
  const layers = [];
  let bounds;
  panel._layers = {clearLayers() { layers.length = 0; }};
  panel._map = {fitBounds(points) { bounds = points; }};
  const layer = (kind) => (coords, options) => ({
    addTo() { layers.push({kind, coords, options}); },
  });
  panel._L = {polyline: layer("line"), circleMarker: layer("dot"), latLngBounds: p => p};
  const points = [0, 100, 200, 320, 220].map((m, i) =>
    [38 + m / 111195, 24, new Date([0,1,2,17,32][i] * 60000).toISOString()]);
  panel._points = points;
  panel.$("timeline").value = 4;
  for (const raw of [false, true, false]) {
    const checkbox = panel.$("raw");
    checkbox.checked = raw;
    checkbox.onchange();
    assert.equal(layers.filter(l => l.kind === "dot").length, raw ? 5 : 2);
    assert.equal(layers.filter(l => l.kind === "line").length, 1);
    assert.deepEqual(bounds, points.slice(0, raw ? 5 : 3).map(p => p.slice(0,2)));
    assert.equal(panel.$("trail-label").textContent, raw ? "Raw GPS · 5 fixes" : "Filtered · 3 of 5 fixes");
    assert.equal(panel._points.length, 5);
  }
});

test("performance distinguishes missing sessions, missing measurements and restricted access", () => {
  const panel = new Panel();
  const trips = {session_count: 0, performance_session_count: 0};
  const telemetry = {trips, trips_status: "ok"};
  const vehicle = {entry_id: "entry", vehicle_id: "101", telemetry};
  panel._vehicles = [vehicle];
  panel._selected = panel._key(vehicle);
  panel.$("trips").replaceChildren = () => {};
  const note = () => {
    panel._renderPerformance();
    return panel.$("performance-note").textContent;
  };
  assert.match(note(), /No cloud sessions matched/);
  trips.session_count = 2;
  assert.match(note(), /No sessions qualify/);
  trips.performance_session_count = 1;
  assert.match(note(), /no usable performance values/);
  Object.assign(trips, {top_speed_kmh: 0, max_lean_degrees: 42, max_braking_g: 0.6});
  assert.match(note(), /1 of 2 sessions.*3 of 4 measurements/);
  assert.equal(panel.$("top-speed").textContent, "0 km/h");
  assert.equal(panel.$("max-accel").textContent, "—");
  telemetry.trips_status = "restricted";
  assert.match(note(), /restricted.*last successful check/);
});
