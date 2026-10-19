import test from "node:test";
import assert from "node:assert/strict";
import { batteryStatus } from "../custom_components/rideet/frontend/battery-utils.js";

const now = Date.parse("2026-10-19T07:23:00Z");
const reading = voltage => ({voltage, measured_at: "2026-10-19T07:02:00Z"});
const status = (voltage, thresholds = {}) => batteryStatus(reading(voltage), thresholds, "ok", now);

test("default voltage boundaries and the reported 12.3 V sample", () => {
  assert.equal(status(11.99).tone, "low");
  assert.equal(status(12.0).tone, "warning");
  assert.equal(status(12.3).tone, "warning");
  assert.equal(status(12.599).tone, "warning");
  assert.equal(status(12.6).tone, "good");
  assert.equal(status(14.2).tone, "good");
});
test("account-specific display thresholds override defaults", () => {
  assert.equal(status(12.3, {red_below:12.4, green_from:12.8}).tone, "low");
  assert.equal(status(12.3, {red_below:11.9, green_from:12.2}).tone, "good");
});
test("invalid or missing readings stay neutral and zero is not missing", () => {
  for (const value of [null, undefined, true, NaN, Infinity, "12.3", -1]) assert.equal(status(value).tone, "neutral");
  assert.equal(status(0).tone, "low");
  assert.equal(batteryStatus({voltage:12.8, measured_at:"bad"}).tone, "neutral");
  assert.equal(batteryStatus(null).tone, "neutral");
});
test("old and unavailable samples never show a current green status", () => {
  assert.deepEqual(batteryStatus({voltage:12.8, measured_at:"2026-10-18T07:22:00Z"}, {}, "ok", now), {tone:"neutral", label:"Old reading"});
  assert.equal(batteryStatus({voltage:12.8, measured_at:"2026-10-18T07:23:00Z"}, {}, "ok", now).tone, "good");
  assert.deepEqual(batteryStatus(reading(12.8), {}, "unavailable", now), {tone:"neutral", label:"Last available"});
  assert.equal(batteryStatus({voltage:12.8, measured_at:"2026-10-20T07:23:00Z"}, {}, "ok", now).tone, "neutral");
});
test("invalid thresholds fall back to the documented defaults", () => {
  for (const thresholds of [{red_below:13, green_from:12}, {red_below:NaN}, {green_from:Infinity}, {red_below:0}]) assert.equal(status(12.3, thresholds).tone, "warning");
});
