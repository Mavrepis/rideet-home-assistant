/* Rideet trip history. Only static markup uses innerHTML. */
const size = 12;
const metrics = {
  top_speed_kmh: ["Top speed", "km/h", 0, "top-speed"],
  max_lean_degrees: ["Maximum lean", "°", 1, "max-lean"],
  max_acceleration_g: ["Acceleration", "g", 2, "max-accel"],
  max_braking_g: ["Braking", "g", 2, "max-braking"],
  distance_km: ["Distance", "km", 2],
  average_speed_kmh: ["Average speed", "km/h", 1],
  duration_s: ["Duration", "min", 1],
};
const icons = [
  "M3 19a10 10 0 1 1 18 0H3ZM12 14l5-6M11 14a1 1 0 1 1 2 0 1 1 0 1 1-2 0",
  "M3 20h18M5 20 17 4M8 16a8 8 0 0 1 6 4",
  "m4 5 7 7-7 7m9-14 7 7-7 7",
  "M4 5v14m9-14-7 7 7 7m8-14-7 7 7 7",
];
const records = Object.entries(metrics).filter(([, m]) => m[3]);
export const recordMarkup = records.map(([, [label,,,id]], i) => `
  <button class="record" id="record-${id}" disabled>
    <span><svg aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[i]}"/></svg>${label}</span>
    <strong id="${id}">—</strong><small id="source-${id}">—</small>
  </button>`).join("");

export const explorerMarkup = `
  <div id="ride-message" class="notice" role="status" hidden></div>
  <div id="explorer" hidden>
    <div class="trip-grid">
      <section class="ride-card ride-library" aria-label="Trip history">
        <div class="ride-head"><h3>Trip history</h3><span id="ride-total" class="muted"></span></div>
        <div class="paging"><button class="secondary" id="newer">‹ Newer</button>
          <select aria-label="Trip page" id="ride-page"></select><button class="secondary" id="older">Older ›</button></div>
        <div id="ride-list"></div>
      </section>
      <div class="ride-workspace">
        <section class="ride-card compare">
          <div class="ride-head"><h3>Compare rides</h3><select aria-label="Compare rides by" id="measure">
            ${Object.entries(metrics).map(([key,[name]]) => `<option value="${key}">${name}</option>`).join("")}
          </select></div>
          <div class="muted chart-context">One bar per trip on this page · Ordered by start date</div>
          <div class="chart-readout" id="chart-value"></div>
          <div class="chart" id="ride-chart" role="group" aria-label="Trips, oldest to newest"></div>
          <div class="ride-head muted"><span id="chart-first"></span><span id="chart-last"></span></div>
        </section>
        <section class="ride-card ride-focus" id="ride-focus" tabindex="-1" aria-labelledby="ride-name">
          <div class="ride-head">
            <div class="ride-title"><span class="eyebrow" id="ride-date"></span><h2 id="ride-name"></h2></div>
            <button id="ride-map" class="show-map" hidden>View on map ↗</button>
            <small id="ride-no-gps" hidden>No saved GPS fixes</small>
          </div>
          <div id="ride-facts" class="facts"></div>
          <div id="ride-max" class="maxima"></div>
          <div class="ride-head lean-choice">
            <span id="lean-values"></span><select id="lean-side" aria-label="Lean sensor orientation">
              <option value="">Signed lean</option><option value="left">Positive = left</option><option value="right">Positive = right</option>
            </select>
          </div>
          <div class="ride-head"><h3 id="session-title">Sessions</h3><span id="session-count" class="muted"></span></div>
          <p id="session-hint" class="hint"></p>
          <div id="session-pager" class="paging">
            <button class="secondary" id="session-prev" aria-label="Previous sessions">‹</button>
            <select id="session-page" aria-label="Session range"></select>
            <button class="secondary" id="session-next" aria-label="Next sessions">›</button>
            <button class="secondary" id="session-latest">Latest</button>
          </div>
          <div id="sessions"></div>

        </section>
      </div>
    </div>
  </div>`;

export function duration(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const minutes = Math.floor(s / 60);
  return minutes < 60 ? `${minutes}m ${s % 60}s` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function metric(row, key, locale) {
  const value = row[key];
  if (!Number.isFinite(value)) return "—";
  if (key === "duration_s") return duration(value);
  const [,unit,precision] = metrics[key];
  return value.toLocaleString(locale, {maximumFractionDigits:precision}) + (unit === "°" ? "" : " ") + unit;
}

export function windowForRide(ride) {
  const start = Date.parse(ride?.start), end = Date.parse(ride?.end);
  return Number.isFinite(start) && end > start ? [ride.start, ride.end] : null;
}

export function mapLabel(row, session = false) {
  if (!windowForRide(row) || !Number.isInteger(row.gps_count) || row.gps_count < 1) return "";
  if (row.gps_count === 1) return "View GPS point ↗";
  return session ? "View session on map ↗" : "View on map ↗";
}

function el(tag, label, cls) {
  const node = document.createElement(tag);
  if (label != null) node.textContent = label;
  if (cls) node.className = cls;
  return node;
}

export class TripExplorer {
  constructor(panel) {
    this.panel = panel;
    this.$ = id => panel.$(id);
    this.serial = 0;
    this.$("ride-page").onchange = e => this.load({offset:Number(e.target.value)});
    this.$("older").onclick = () => this.load({offset:this.page.offset + size});
    this.$("newer").onclick = () => this.load({offset:this.page.offset - size});
    this.$("session-prev").onclick = () => this.sessions(this.page.session_offset - 25);
    this.$("session-next").onclick = () => this.sessions(this.page.session_offset + 25);
    this.$("session-page").onchange = e => this.sessions(Number(e.target.value));
    this.$("session-latest").onclick = () => this.sessions(Math.floor((this.ride.session_count - 1) / 25) * 25);
    this.$("measure").onchange = () => this.chart();
    this.$("lean-side").onchange = () => this.detail();
    this.$("ride-map").onclick = () => this.panel.showRideMap(this.ride);
  }

  get locale() { return this.panel._hass?.locale?.language || undefined; }
  get ride() { return this.page?.rides.find(r => r.id === this.page.selected); }
  date(iso, short = false) {
    if (!iso) return "Undated";
    return new Date(iso).toLocaleDateString(this.locale, {timeZone:this.panel._zone,
      day:"numeric", month:"short", year:short ? undefined : "numeric"});
  }
  range(row, compact = false, includeTime = false) {
    if (!row.start) return "Undated";
    if (!windowForRide(row) || this.date(row.start) === this.date(row.end)) {
      return includeTime ? this.panel._format(row.start) : this.date(row.start, compact);
    }
    const format = new Intl.DateTimeFormat(this.locale, {
      timeZone:this.panel._zone, day:"numeric", month:"short", year:"numeric"
    });
    const first = new Date(row.start), last = new Date(row.end);
    if (compact && format.formatToParts(first).find(p => p.type === "year")?.value ===
        format.formatToParts(last).find(p => p.type === "year")?.value) {
      return this.date(row.start,true) + " – " + this.date(row.end,true);
    }
    return format.formatRange(first, last);
  }
  value(row,key) { return metric(row, key, this.locale); }

  reset() {
    this.serial++;
    this.page = null;
    this.snapshot = null;
    this.$("explorer").hidden = true;
    this.$("ride-message").hidden = true;
    this.$("lean-side").value = "";
  }

  sync(force = false) {
    const v = this.panel._vehicle;
    const data = v?.telemetry;
    const valid = data?.trips_status === "ok";
    if (this.vehicle !== v) {
      if (!v || this.vehicleKey !== this.panel._key(v)) this.reset();
      this.vehicle = v;
      this.vehicleKey = v && this.panel._key(v);
    }
    for (const [key,[,,,id]] of records) {
      const record = valid && data.trips?.records?.[key];
      const button = this.$("record-" + id);
      button.disabled = !record;
      this.$("source-" + id).textContent = record ? "Trip · " + this.range(record) + "  ↗" : "No linked trip";
      button.onclick = record ? () => this.load({trip_id:record.id}, true) : null;
    }
    if (!valid || !data.trips?.trip_count) {
      this.reset();
      this.message(valid ? "No recorded trips for this bike." : "");
      return;
    }
    if (this.panel._view !== "rides") return;
    const snapshot = JSON.stringify([data.trips_checked_at, v.history_count, v.position?.location_time]);
    if (force || this.snapshot !== snapshot) {
      this.snapshot = snapshot;
      this.load(this.ride ? {trip_id:this.ride.id, session_offset:this.page.session_offset} : {});
    }
  }

  message(text) {
    const box = this.$("ride-message");
    box.hidden = !text;
    box.textContent = text;
  }

  async load(params = {}, focus = false) {
    const request = ++this.serial;
    const v = this.panel._vehicle;
    if (!v) return;
    const root = this.$("explorer");
    root.setAttribute("aria-busy","true");
    this.message(this.page ? "" : "Loading trips…");
    try {
      const page = await this.panel._hass.callWS({type:"rideet/trips",entry_id:v.entry_id,
        vehicle_id:v.vehicle_id,limit:size,...params});
      if (request !== this.serial || !this.panel.isConnected) return;
      const keepOpen = this.page && this.page.selected === page.selected && this.page.session_offset === page.session_offset
        ? [...this.$("sessions").children].map(node => node.open) : [];
      this.page = page;
      this.message(this.ride ? "" : "No rides available.");
      root.hidden = !this.ride;
      if (!this.ride) return;
      this.library();
      this.chart();
      this.detail();
      for (const [i,node] of [...this.$("sessions").children].entries()) {
        if (keepOpen[i]) node.open = true;
      }
      if (focus) {
        this.$("ride-focus").focus({preventScroll:true});
        this.$("ride-focus").scrollIntoView({block:"nearest"});
      }
    } catch (error) {
      if (request !== this.serial) return;
      if (error.code === "not_found" && params.trip_id) {
        this.page = null;
        return this.load();
      }
      this.reset();
      root.removeAttribute("aria-busy");
      this.message("Could not load trips. Use Refresh to try again.");
    } finally {
      if (request === this.serial) root.removeAttribute("aria-busy");
    }
  }

  library() {
    const {offset,total,rides,selected} = this.page;
    this.$("ride-total").textContent = `${offset+1}–${offset+rides.length} of ${total}`;
    this.$("newer").disabled = offset === 0;
    this.$("older").disabled = offset + size >= total;
    const select = this.$("ride-page");
    select.replaceChildren(...Array.from({length:Math.ceil(total/size)}, (_,i) =>
      new Option(`Page ${i+1}`, String(i*size))));
    select.value = String(offset);
    this.$("ride-list").replaceChildren(...rides.map(ride => {
      const row = el("button",null,"ride-row");
      row.setAttribute("aria-pressed",String(ride.id === selected));
      const info = el("span");
      const dates = this.range(ride,false,true);
      info.append(el("strong",ride.title),el("small",dates));
      const stats = el("span");
      stats.append(el("strong",this.value(ride,"distance_km")),el("small",duration(ride.duration_s)));
      row.append(info,stats);
      row.onclick = () => this.load({trip_id:ride.id}, true);
      return row;
    }));
  }

  chart() {
    const key = this.$("measure").value;
    const rows = [...this.page.rides].reverse();
    const max = Math.max(0,...rows.map(r => r[key] ?? 0));
    const read = row => {
      this.$("chart-value").textContent = this.range(row,false,true) + " · " + this.value(row,key) + (row.session_count > 1 ? " · " + row.session_count.toLocaleString(this.locale) + " sessions" : "");
    };
    read(this.ride);
    this.$("chart-first").textContent = this.range(rows[0], true);
    this.$("chart-last").textContent = rows.length > 1 ? this.range(rows.at(-1), true) : "";
    this.$("ride-chart").replaceChildren(...rows.map(row => {
      const bar = el("button",null,"chart-bar");
      const value = row[key];
      const formatted = this.value(row,key);
      bar.title = `${this.range(row,false,true)} · ${row.title} · ${formatted}`;
      bar.setAttribute("aria-label",bar.title);
      bar.setAttribute("aria-pressed",String(row.id === this.ride.id));
      const fill = el("span");
      fill.style.height = Number.isFinite(value) ? Math.max(2,max ? 100*value/max : 0) + "%" : "0";
      bar.append(fill);
      if (!Number.isFinite(value)) bar.append(el("small","—"));
      bar.onmouseenter = bar.onfocus = () => read(row);
      bar.onmouseleave = bar.onblur = () => read(this.ride);
      bar.onclick = () => this.load({trip_id:row.id},true);
      return bar;
    }));
  }

  async sessions(offset) {
    await this.load({trip_id:this.ride.id,session_offset:offset});
    if (this.ride) this.$("session-title").scrollIntoView({block:"start"});
  }

  facts(target,row,keys) {
    target.replaceChildren(...keys.map(k => {
      const node = el("div");
      node.append(el("small",metrics[k][0]),el("strong",this.value(row,k)));
      return node;
    }));
  }

  lean(row) {
    const side = this.$("lean-side").value;
    const positive = side ? (side === "left" ? "Left" : "Right") : "+";
    const negative = side ? (side === "left" ? "Right" : "Left") : "−";
    const angle = n => Number.isFinite(n) ? n.toLocaleString(this.locale,{maximumFractionDigits:1})+"°" : "—";
    return `${positive} ${angle(row.positive_lean)}   /   ${negative} ${angle(row.negative_lean)}`;
  }

  detail() {
    const row = this.ride;
    const {sessions,session_offset:offset} = this.page;
    this.$("ride-name").textContent = row.title;
    const start = this.panel._format(row.start);
    const end = windowForRide(row) && this.panel._format(row.end);
    this.$("ride-date").textContent = end ? start + " – " + end : start;
    const label = mapLabel(row);
    this.$("ride-map").hidden = !label;
    this.$("ride-map").textContent = label;
    this.$("ride-map").title = label ? row.gps_count.toLocaleString(this.locale) + (row.gps_count === 1 ? " saved GPS fix" : " saved GPS fixes") : "";
    this.$("ride-no-gps").hidden = !!label;
    this.facts(this.$("ride-facts"),row,["distance_km","duration_s","average_speed_kmh"]);
    this.facts(this.$("ride-max"),row,records.map(([key]) => key));
    this.$("lean-values").textContent = "Lean   " + this.lean(row);
    this.$("session-count").textContent = row.session_count ? `${row.eligible_count} of ${row.session_count} count toward records` : "";
    this.$("session-hint").textContent = !row.session_count ? "Rideet did not link any sessions to this trip. Its performance values are unknown."
      : row.eligible_count < row.session_count ? "Sessions marked as omitted do not contribute to trip records." : "";
    this.$("session-pager").hidden = row.session_count <= 25;
    this.$("session-prev").disabled = offset === 0;
    this.$("session-next").disabled = offset + sessions.length >= row.session_count;
    this.$("session-latest").disabled = this.$("session-next").disabled;
    const ranges = Array.from({length:Math.ceil(row.session_count / 25)}, (_,i) =>
      new Option((i*25+1) + "–" + Math.min((i+1)*25,row.session_count),String(i*25)));
    this.$("session-page").replaceChildren(...ranges);
    this.$("session-page").value = String(offset);
    this.$("session-title").textContent = "Sessions · " + row.session_count;
    this.$("sessions").replaceChildren(...sessions.map((session,i) => {
      const item = el("details");
      const heading = el("summary");
      heading.append(el("strong",`${offset+i+1} · ${session.start ? this.panel._format(session.start) : "Session"}${session.eligible ? "" : " · Omitted"}`),
        el("span",this.value(session,"distance_km")+"  ·  "+duration(session.duration_s)));
      const stats = el("div",null,"maxima");
      this.facts(stats,session,records.map(([key]) => key));
      item.append(heading,stats,el("p","Lean  "+this.lean(session)+"   ·   Average speed  "+this.value(session,"average_speed_kmh"),"hint"));
      const action = mapLabel(session,true);
      if (action) {
        const map = el("button",action,"secondary");
        map.onclick = () => this.panel.showRideMap({...session,title:"Session " + (offset+i+1)},map);
        item.append(map);
      } else {
        item.append(el("p","No saved GPS fixes during this session.","hint"));
      }
      return item;
    }));
  }
}
