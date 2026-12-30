import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import test from "node:test";
import {reading,slices} from "../custom_components/rideet/frontend/maintenance.js";

test("odometer units, missing mileage, completed and overdue occurrences",()=>{
  assert.equal(reading("10000","mi"),16093);
  assert.equal(reading("1234","km"),1234);
  const group={events:[{target:900},{target:1100},{target:1200,done:true},{target:800},{target:1000}]};
  assert.deepEqual(slices(group,1000).past.map(x=>x.target),[900,800]);
  assert.deepEqual(slices(group,1000).upcoming.map(x=>x.target),[1000,1100]);
  assert.equal(slices(group,null).upcoming.length,4);
  assert.equal(slices(group,1000).completed.length,1);
});

test("calendar targets use the local month even without mileage",()=>{
  const group={events:[{month:"2030-01"},{month:"2027-12"},{month:"2028-01"},{month:"2026-12",done:true}]};
  const parts=slices(group,null,"2028-01");
  assert.deepEqual(parts.upcoming.map(e=>e.month),["2028-01","2030-01"]);
  assert.deepEqual(parts.past.map(e=>e.month),["2027-12"]);
  assert.equal(parts.completed.length,1);
});

const chrome = ["/usr/bin/google-chrome","/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find(p=>existsSync(p));
test("maintenance at mobile and desktop widths, confirmation and cancellation", {skip:!chrome},()=>{
  const dir=mkdtempSync(join(tmpdir(),"rideet-maint-"));
  const read = name => readFileSync(new URL("../custom_components/rideet/frontend/"+name,import.meta.url),"utf8");
  try {
    const file=join(dir,"view.html");
    writeFileSync(file,`<!doctype html><body><div id="host"></div><script type="module">
    ${read("maintenance.js")}
    try {
      const host=document.getElementById("host"), root=host.attachShadow({mode:"open"});
      root.innerHTML="<style>"+${JSON.stringify(read("rideet-panel.css"))}+"</style><main><section id='maintenance-view'></section></main>";
      const writes=[];
      const data={km:1200,groups:[{name:"<Oil>",repeat:1000,events:[{target:1400,id:1},{target:2400,id:2}]}],revision:"rev",reading_version:"odo",can_write:true};
      Object.assign(data,{registration_month:"2022-10",current_month:"2026-12"});
      const panel={$:id=>root.getElementById(id),_vehicle:{entry_id:"entry",vehicle_id:"101",name:"Test vehicle"},_view:"maintenance",_selected:"a",
        _hass:{callWS:async p=>{if(p.confirm) writes.push(p);return data;}}};
      const view=new MaintenanceView(panel);
      await view.sync();
      const click=t=>[...(root.querySelector("dialog[open]") || root).querySelectorAll("button")].find(b=>b.textContent===t).click();
      const check=(v,msg)=>{if(!v)throw Error(msg);};
      for(const width of [1280,768,390,320]) {
        host.style.width=width+"px";
        check(host.scrollWidth<=width+1,"layout at "+width);
      }
      check(root.querySelector("h3").textContent==="<Oil>","unsafe label");
      click("+ Add task");
      const inputs=root.querySelectorAll("input");
      inputs[0].value="New task"; inputs[1].value="1500"; inputs[2].value="500";
      click("Review");click("Back");click("Cancel");
      check(!writes.length,"cancel");
      click("Correct reading");
      root.querySelector("dialog[open] select").value="mi";
      root.querySelector("dialog[open] input").value="10000";
      click("Review");
      check(!writes.length && root.querySelector("dialog[open]").textContent.includes(fmt(16093)),"review");
      click("Confirm in Rideet");
      await Promise.resolve();await Promise.resolve();await Promise.resolve();
      check(writes.length===1 && writes[0].km===16093 && writes[0].revision==="odo","correct");
      const select=root.querySelector(".service-card select");
      select.value="1";select.onchange();
      click("Complete"); root.querySelector("dialog[open] input").value="2100";
      click("Review");click("Confirm in Rideet");
      await Promise.resolve();await Promise.resolve();await Promise.resolve();
      check(writes.length===2 && writes[1].event_id===2 && writes[1].km===2100,"complete");
      click("+ Add task");
      const fields=root.querySelectorAll("dialog[open] input");
      fields[0].value="Custom";fields[1].value="4100";fields[2].value="1000";
      click("Review");click("Confirm in Rideet");
      check(writes.length===3 && writes[2].repeat===1000 && writes[2].name==="Custom","create");
      await Promise.resolve();await Promise.resolve();await Promise.resolve();
      click("+ Add task");
      const dialog=root.querySelector("dialog[open]");
      const mode=dialog.querySelector("select");
      mode.value="month";mode.onchange();
      dialog.querySelector("input").value="Filter";
      dialog.querySelector("input[type=month]").value="2028-12";
      dialog.querySelector("input[type=number]:enabled").value="24";
      click("Review");
      check(dialog.textContent.includes("2028") && dialog.textContent.includes("24 months") && writes.length===3,"calendar review");
      data.groups.push({name:"Filter",repeat_months:24,events:[{month:"2028-12",id:9},{month:"2030-12",id:10}]});
      click("Confirm in Rideet");
      await Promise.resolve();await Promise.resolve();await Promise.resolve();
      check(writes.length===4 && writes[3].month==="2028-12" && writes[3].repeat===24 && !("km" in writes[3]),"month request");
      check(root.textContent.includes("Every 24 months") && root.textContent.includes("24 months remaining"),"month card");
      click("Complete");root.querySelector("dialog[open] input").value="1300";
      click("Review");click("Confirm in Rideet");
      check(writes.length===5 && writes[4].event_id===9 && writes[4].km===1300,"calendar completion");
      document.body.textContent="passed";
    }catch(error){document.body.textContent=error.stack;}
    </script></body>`);
    const html=execFileSync(chrome,["--headless","--disable-gpu","--user-data-dir="+dir+"/profile","--dump-dom",pathToFileURL(file).href],
      {timeout:30000,encoding:"utf8",stdio:["ignore","pipe","pipe"]});
    assert.match(html,/<body>passed<\/body>/);
  } finally {rmSync(dir,{recursive:true,force:true});}
});
