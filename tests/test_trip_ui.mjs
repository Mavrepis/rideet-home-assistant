import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import test from "node:test";
import {duration,metric,windowForRide,TripExplorer} from "../custom_components/rideet/frontend/trip-explorer.js";

test("format short and long rides, zero readings and missing values", () => {
  assert.equal(duration(30), "30s");
  assert.equal(duration(3620), "1h 0m");
  assert.equal(duration(null),"—");
  assert.equal(metric({top_speed_kmh:0},"top_speed_kmh","en"),"0 km/h");
  assert.equal(metric({},"distance_km","en"),"—");
  const start = "2026-10-12T10:00:00Z", end = "2026-10-12T11:00:00Z";
  assert.deepEqual(windowForRide({start,end}), [start,end]);
  assert.equal(windowForRide({start,end:start}),null);
  assert.equal(windowForRide({start:end,end:start}),null);
  assert.equal(windowForRide({start}),null);
});

test("late trip responses cannot populate a different bike",async () => {
  const elements = new Map();
  let resolve;
  const panel = {
    _vehicle:{entry_id:"one", vehicle_id:"101"}, isConnected:true,
    $(id) {
      if (!elements.has(id)) elements.set(id,{setAttribute(){},removeAttribute(){}});
      return elements.get(id);
    },
    _hass:{callWS: () => new Promise(done => {resolve=done;})},
  };
  const explorer = new TripExplorer(panel);
  const pending = explorer.load();
  explorer.reset();
  resolve({selected:"old",rides:[{id:"old"}]});
  await pending;
  assert.equal(explorer.page,null);
  assert.equal(panel.$("explorer").hidden,true);
});

// The Linux CI runner includes Chrome. Mount the actual explorer and its styles
// in a temporary page with synthetic rides. No HA accounts or network requests.
const chrome = "/usr/bin/google-chrome";
test("mobile and desktop trip layout, record navigation and map handoff",
  {skip:!existsSync(chrome)}, () => {
    const dir = mkdtempSync(join(tmpdir(),"rideet-ui-"));
    const read = name => readFileSync(new URL("../custom_components/rideet/frontend/"+name,import.meta.url),"utf8");
    try {
      const file = join(dir,"preview.html");
      writeFileSync(file, `<!doctype html><meta charset="utf-8"><body><div id="host"></div>
        <script type="module">
          ${read("trip-explorer.js")}
          try {
            const host = document.getElementById("host");
            const root = host.attachShadow({mode:"open"});
            root.innerHTML = '<style>'+ ${JSON.stringify(read("rideet-panel.css"))} +'</style><main><section class="performance"><div class="records">'+recordMarkup+'</div>'+explorerMarkup+'</section></main>';
            const $ = id => root.getElementById(id);
            const rides = Array.from({length:12},(_,i)=>({id:String(i),title:"Test ride to the mountains "+i,start:"2026-10-12T10:00:00Z",end:"2026-10-12T11:00:00Z",duration_s:3600,distance_km:12.4,top_speed_kmh:120-i,session_count:405,eligible_count:405}));
            const telemetry = {trips_status:"ok",trips_checked_at:"now",trips:{trip_count:12,records:{top_speed_kmh:{id:"0",start:rides[0].start}}}};
            let opened;
            const panel = {$,isConnected:true,_view:"rides",_zone:"UTC",_key:()=>"bike",_format:t=>t,_vehicle:{telemetry},showRideMap:r=>{opened=r;},
              _hass:{callWS:async p=>({offset:0,rides,total:12,selected:p.trip_id||"0",session_offset:p.session_offset||0,sessions:[{...rides[0],eligible:true}]})}};
            const app = new TripExplorer(panel);
            for (const width of [1280,768,390,320]) {
              host.style.width=width+"px";
              app.sync(true);
              await Promise.resolve();
              if ($("explorer").hidden || host.scrollWidth > width+1) throw Error("layout at "+width+" "+host.scrollWidth+" "+$("ride-message").textContent);
              $("ride-list").children[4].click();
              await Promise.resolve();
              if (!$("ride-name").textContent.endsWith("4")) throw Error("selection");
              $("ride-map").click();
              if (opened.id!=="4") throw Error("map");
              $("session-latest").click();
              await Promise.resolve();
              if (app.page.session_offset!==400) throw Error("jump to last session page");
              $("sessions").querySelector("summary").click();
              $("sessions").querySelector("button").click();
              if (opened.title!=="Session 401") throw Error("session map");
              $("record-top-speed").click();
              await Promise.resolve();
              if (app.ride.id!=="0" || !$("sessions").childElementCount || $("ride-chart").childElementCount!==12) throw Error("record");
            }
            document.body.textContent="passed";
          } catch(error) { document.body.textContent=error.stack; }
        </script></body>`);
      const html = execFileSync(chrome,["--headless","--disable-gpu","--user-data-dir="+dir+"/profile","--dump-dom",pathToFileURL(file).href],
        {timeout:30000,encoding:"utf8",stdio:["ignore","pipe","pipe"]});
      assert.match(html,/<body>passed<\/body>/);
    } finally { rmSync(dir,{recursive:true,force:true}); }
  });
