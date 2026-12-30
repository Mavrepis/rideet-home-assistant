import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import test from "node:test";
import {duration,metric,mapLabel,windowForRide,TripExplorer} from "../custom_components/rideet/frontend/trip-explorer.js";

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

test("only offer map actions for archived fixes within a valid window", () => {
  const ride = {start:"2026-07-01T10:00:00Z",end:"2026-12-21T11:00:00Z"};
  for (const gps_count of [undefined,0,-1,null]) assert.equal(mapLabel({...ride,gps_count},true),"");
  assert.equal(mapLabel({...ride,end:null,gps_count:2}),"");
  assert.equal(mapLabel({...ride,gps_count:1},true),"View GPS point ↗");
  assert.equal(mapLabel({...ride,gps_count:2},true),"View session on map ↗");
  assert.equal(mapLabel({...ride,gps_count:3}),"View on map ↗");
});

test("comparison dates use the HA time zone and show both years when needed", () => {
  const explorer = new TripExplorer({$:()=>({}),_zone:"Europe/Athens",_hass:{locale:{language:"en-US"}}});
  const ride = {start:"2026-06-30T22:00:00Z",end:"2026-12-21T11:00:00Z"};
  assert.equal(explorer.range(ride,true),"Jul 1 – Dec 21");
  assert.match(explorer.range({...ride,end:"2026-12-31T23:00:00Z"},true),/2026.*2027/);
  assert.equal(explorer.range({...ride,end:"2026-07-01T01:00:00Z"},true),"Jul 1");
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
const chrome = process.platform === "darwin" ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" : "/usr/bin/google-chrome";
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
            const rides = Array.from({length:12},(_,i)=>({id:String(i),title:"Test ride to the mountains "+i,gps_count:i===5?0:3,start:"2026-06-15T10:00:00Z",end:"2026-06-15T11:00:00Z",duration_s:3600,distance_km:12.4,top_speed_kmh:120-i,session_count:405,eligible_count:405}));
            Object.assign(rides[0],{start:"2026-07-01T10:00:00Z",end:"2026-12-21T11:00:00Z"});
            const telemetry = {trips_status:"ok",trips_checked_at:"now",trips:{trip_count:12,records:{top_speed_kmh:{id:"0",start:rides[0].start,end:rides[0].end}}}};
            let opened;
            const panel = {$,isConnected:true,_view:"rides",_zone:"UTC",_key:()=>"bike",_format:t=>t,_vehicle:{telemetry},showRideMap:r=>{opened=r;},
              _hass:{locale:{language:"en-US"},callWS:async p=>({offset:0,rides,total:12,selected:p.trip_id||"0",session_offset:p.session_offset||0,sessions:[{...rides[0],gps_count:p.trip_id==="5"?0:1,eligible:true}]})}};
            const app = new TripExplorer(panel);
            for (const width of [1280,768,390,320]) {
              host.style.width=width+"px";
              app.sync(true);
              await Promise.resolve();
              if ($("explorer").hidden || host.scrollWidth > width+1) throw Error("layout at "+width+" "+host.scrollWidth+" "+$("ride-message").textContent);
              if ($("chart-last").textContent!=="Jul 1 – Dec 21" || !$("chart-value").textContent.includes("405 sessions") ||
                  !$("chart-value").textContent.includes("Dec 21") || !$("source-top-speed").textContent.includes("Dec 21")) throw Error("multi-day labels");
              $("ride-list").children[5].click();
              await Promise.resolve();
              if (!$("ride-map").hidden || $("ride-no-gps").hidden || $("sessions").querySelector("button")) throw Error("empty maps");
              $("ride-list").children[4].click();
              await Promise.resolve();
              if ($("ride-map").hidden || !$("ride-name").textContent.endsWith("4")) throw Error("selection");
              $("ride-map").click();
              if (opened.id!=="4") throw Error("map");
              $("session-latest").click();
              await Promise.resolve();
              if (app.page.session_offset!==400) throw Error("jump to last session page");
              $("sessions").querySelector("summary").click();
              if (!$("sessions").querySelector("button").textContent.includes("GPS point")) throw Error("single fix");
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
