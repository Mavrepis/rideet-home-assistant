/* Pure map helpers shared by the panel and its tests. */
export function dateWindow(range, day, zone, now = new Date()) {
  if (range !== "day") {
    return [new Date(now.getTime() - Number(range) * 3600000).toISOString(), now.toISOString()];
  }
  const midnight = (date) => {
    const [y, m, d] = date.split("-").map(Number);
    const target = Date.UTC(y, m - 1, d);
    let guess = target;
    const formatter = new Intl.DateTimeFormat("en-GB", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    });
    for (let i = 0; i < 3; i++) {
      const parts = Object.fromEntries(formatter.formatToParts(new Date(guess)).map(p => [p.type, p.value]));
      const actual = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second);
      guess += target - actual;
    }
    return guess;
  };
  const next = new Date(`${day}T12:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return [new Date(midnight(day)).toISOString(), new Date(midnight(next.toISOString().slice(0, 10)) - 1).toISOString()];
}

function distanceKm(prev, point) {
  const radians = value => value * Math.PI / 180;
  const a = Math.sin(radians(point[0] - prev[0]) / 2) ** 2
    + Math.cos(radians(prev[0])) * Math.cos(radians(point[0]))
    * Math.sin(radians(point[1] - prev[1]) / 2) ** 2;
  return 12742 * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function splitSegments(points, filterDrift = false) {
  const segments = [];
  let segment = [];
  for (const point of points) {
    if (segment.length) {
      const prev = segment[segment.length - 1];
      const hours = (Date.parse(point[2]) - Date.parse(prev[2])) / 3600000;
      const km = distanceKm(prev, point);
      // Split at slow, local changes so stops never create a shortcut.
      const drift = filterDrift && km < 0.25 && km / hours < 3;
      if (drift || hours > 0.5 || hours <= 0 || km / hours > 300) {
        segments.push(segment);
        segment = [];
      }
    }
    segment.push(point);
  }
  if (segment.length) segments.push(segment);
  // Drop isolated fixes and compact clusters, keeping fine detail on rides.
  if (!filterDrift) return segments;
  return segments.filter(run => run.some(p => distanceKm(run[0], p) >= 0.05));
}
