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
