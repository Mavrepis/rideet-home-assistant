// Voltage bands are configurable display thresholds, not battery-health tests.
export function batteryStatus(reading, thresholds = {}, cloudStatus = "ok", now = Date.now()) {
  const voltage = reading?.voltage;
  const measured = Date.parse(reading?.measured_at);
  if (!Number.isFinite(voltage) || voltage < 0 || !Number.isFinite(measured)) {
    return {tone: "neutral", label: "Unknown"};
  }
  if (cloudStatus !== "ok") return {tone: "neutral", label: "Last available"};
  if (measured > now + 5 * 60000) return {tone: "neutral", label: "Check timestamp"};
  if (now - measured > 24 * 3600000) return {tone: "neutral", label: "Old reading"};
  let red = thresholds.red_below ?? 12.0;
  let green = thresholds.green_from ?? 12.6;
  if (!Number.isFinite(red) || !Number.isFinite(green) || red < 1 || green > 24 || green <= red) {
    red = 12.0; green = 12.6;
  }
  if (voltage < red) return {tone: "low", label: "Low voltage"};
  if (voltage < green) return {tone: "warning", label: "Getting low"};
  return {tone: "good", label: "OK voltage"};
}
