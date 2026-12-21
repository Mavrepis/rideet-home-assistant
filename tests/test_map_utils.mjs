import test from "node:test";
import assert from "node:assert/strict";
import { dateWindow, splitSegments } from "../custom_components/rideet/frontend/map-utils.js";

test("rolling ranges use elapsed time", () => {
  const window = dateWindow("24", "", "Europe/Athens", new Date("2026-10-19T06:00:00Z"));
  assert.deepEqual(window, ["2026-10-18T06:00:00.000Z", "2026-10-19T06:00:00.000Z"]);
});
test("Athens calendar day is converted to UTC", () => {
  assert.deepEqual(dateWindow("day", "2026-10-19", "Europe/Athens"), ["2026-10-18T21:00:00.000Z", "2026-10-19T20:59:59.999Z"]);
});
test("daylight saving transitions preserve local day boundaries", () => {
  const [start, end] = dateWindow("day", "2026-10-25", "Europe/Athens");
  assert.equal((Date.parse(end) + 1 - Date.parse(start)) / 3600000, 25);
  const spring = dateWindow("day", "2026-03-29", "Europe/Athens");
  assert.equal((Date.parse(spring[1]) + 1 - Date.parse(spring[0])) / 3600000, 23);
});
test("recorded gaps do not become continuous route lines", () => {
  const points = [[38,24,"2026-10-19T06:00:00Z"], [38.001,24,"2026-10-19T06:05:00Z"], [38.002,24,"2026-10-19T07:00:00Z"]];
  assert.deepEqual(splitSegments(points).map(s => s.length), [2,1]);
});
test("impossible jumps and simultaneous fixes split routes", () => {
  const points = [[38,24,"2026-10-19T06:00:00Z"], [50,24,"2026-10-19T06:01:00Z"], [50.01,24,"2026-10-19T06:01:00Z"]];
  assert.deepEqual(splitSegments(points).map(s => s.length), [1,1,1]);
});
test("empty history is supported", () => assert.deepEqual(splitSegments([]), []));

const fix = (meters, minutes) =>
  [38 + meters / 111195, 24, new Date(minutes * 60000).toISOString()];

test("parking drift disappears without changing the raw timeline", () => {
  const points = [fix(0,0), fix(120,14), fix(30,29), fix(170,75)];
  const original = structuredClone(points);
  assert.deepEqual(splitSegments(points, true), []);
  assert.deepEqual(splitSegments(points).flat(), original);
  assert.deepEqual(points, original);
});

test("stops separate rides and retain moving fixes near the endpoints", () => {
  const ride = [fix(500,0), fix(30,1), fix(0,1.1)];
  const departure = [fix(90,31), fix(300,32)];
  assert.deepEqual(splitSegments([...ride, fix(150,16), ...departure], true), [ride, departure]);
});

test("compact jitter is hidden while short rides survive", () => {
  const points = [fix(0,0), fix(35,0.1), fix(5,0.2)];
  assert.deepEqual(splitSegments(points, true), []);
  points.push(fix(80,0.5));
  assert.deepEqual(splitSegments(points, true), [points]);
});
