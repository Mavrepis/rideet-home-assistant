const fmt = value => Number.isFinite(value) ? value.toLocaleString() + " km" : "Unknown";
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const button = (text, fn, cls = "secondary") => {
  const node = el("button", text, cls);
  node.type = "button";
  node.onclick = fn;
  return node;
};

export function reading(value, unit) {
  return Math.round(Number(value) * (unit === "mi" ? 1.609344 : 1));
}

export function slices(group, km) {
  const parts = { upcoming: [], past: [], completed: [] };
  for (const event of group.events) {
    if (event.skipped) continue;
    if (event.done) parts.completed.push(event);
    else if (Number.isFinite(km) && Number.isFinite(event.target) && event.target < km) parts.past.push(event);
    else parts.upcoming.push(event);
  }
  parts.upcoming.sort((a,b) => a.target - b.target);
  parts.past.sort((a,b) => b.target - a.target);
  parts.completed.sort((a,b) => (b.at || "").localeCompare(a.at || ""));
  return parts;
}

export class MaintenanceView {
  constructor(panel) {
    this.panel = panel;
    this.root = panel.$("maintenance-view");
    this.seq = 0;
  }
  reset() {
    this.seq++;
    this.key = this.data = null;
    this.dialog?.close();
    this.root.replaceChildren();
  }
  sync(force = false) {
    const p = this.panel;
    if (p._view !== "maintenance" || !p._vehicle) {
      if (this.key) this.reset();
      return;
    }
    if (p._selected !== this.key) {
      this.reset();
      this.key = p._selected;
      this.filter = null;
    } else if (this.busy || this.dialog?.open || this.loading || (!force && Date.now() - this.last < 300000)) return;
    return this.fetch();
  }
  request(type, params = {}) {
    const {entry_id,vehicle_id} = this.panel._vehicle;
    return this.panel._hass.callWS({type,entry_id,vehicle_id,...params});
  }
  async fetch(message = "") {
    const seq = ++this.seq;
    this.loading = true;
    this.root.replaceChildren(el("p","Checking Rideet maintenance…","hint"));
    try {
      const result = await this.request("rideet/maintenance");
      if (seq !== this.seq) return;
      this.data = result;
      this.render(message);
    } catch (error) {
      if (seq === this.seq) this.root.replaceChildren(el("p",message+" "+(error.message || "Maintenance unavailable. Try Refresh."),"notice error"));
    } finally {
      if (seq === this.seq) {
        this.last = Date.now();
        this.loading = false;
      }
    }
  }
  render(message = "") {
    const {km,groups,can_write} = this.data;
    const root = this.root;
    root.replaceChildren();
    if (message) {
      const alert = el("p",message,"notice");
      alert.setAttribute("role","status");
      root.append(alert);
    }
    const bar = el("div",undefined,"service-bar");
    const odo = el("div");
    odo.append(el("span","RIDEET ODOMETER","eyebrow"), el("h2",fmt(km)));
    if (Number.isFinite(km)) odo.append(el("small",Math.round(km/1.609344).toLocaleString()+" mi · Rideet estimate"));
    else odo.append(el("small","Distance unavailable. Showing all open targets."));
    bar.append(odo);
    if (can_write) {
      if (this.data.reading_version) bar.append(button("Correct reading",()=>this.edit("correct")));
      bar.append(button("+ Add task",()=>this.edit("create"),"service-primary"));
    }
    root.append(bar);
    const entries = groups.map(group=>({group,...slices(group,km)}));
    const filters = {upcoming:km == null ? "Open" : "Upcoming",past:"Past target",completed:"Completed"};
    const active = this.filter ||= Object.keys(filters).find(f=>entries.some(x=>x[f].length)) || "upcoming";
    const tabs = el("div",undefined,"service-filters");
    for (const [id,label] of Object.entries(filters)) {
      if (km == null && id === "past") continue;
      const count = entries.filter(x=>x[id].length).length;
      const b = button(label+" · "+count,()=>{this.filter=id; this.render();});
      b.setAttribute("aria-pressed",String(active === id));
      tabs.append(b);
    }
    root.append(tabs);
    const visible = entries.filter(x=>x[active].length);
    visible.sort((a,b)=>(a[active][0].target-b[active][0].target)*(active==="upcoming"?1:-1));
    if (!visible.length) root.append(el("p","No schedules in this view.","hint"));
    for (const item of visible) {
      const {group} = item;
      const rows = item[active];
      const card = el("article",undefined,"service-card");
      const title = el("div");
      title.append(el("h3",group.name),el("small",group.repeat ? "Every "+fmt(group.repeat) : "Single service"));
      const target = el("div");
      const action = el("div");
      const select = el("select");
      select.setAttribute("aria-label",group.name+" mileage target");
      rows.forEach((event,i)=>select.append(new Option(fmt(event.target),String(i))));
      const change = () => {
        const event = rows[Number(select.value)];
        const delta = Number.isFinite(event.target) && Number.isFinite(km) ? event.target-km : null;
        const text = event.done ? "Completed "+(event.at ? this.panel._format(event.at) : "")+" · "+fmt(event.km)
          : delta === null ? "Service target" : delta < 0 ? fmt(-delta)+" past target" : delta === 0 ? "Due now" : fmt(delta)+" remaining";
        target.replaceChildren(rows.length>1 ? select : el("strong",fmt(event.target)), el("small",text,delta<0 && !event.done ? "late":""));
        action.replaceChildren();
        if (!event.done && can_write && Number.isFinite(event.target)) action.append(button("Complete",()=>this.edit("complete",group,event)));
      };
      select.onchange=change;
      change();
      card.append(title,target,action);
      root.append(card);
    }
    root.append(el("p","Counts show schedules. Choose a mileage target to see another occurrence. Changes sync to the Rideet app.","hint"));
  }
  edit(action,group,event) {
    if (this.busy || this.dialog?.open) return;
    const key=this.key, seq=this.seq, bike=this.panel._vehicle.name;
    const correct=action==="correct", create=action==="create";
    const title = create ? "Add task" : correct ? "Correct odometer" : "Complete service";
    const d = this.dialog = el("dialog");
    d.setAttribute("aria-label",title);
    d.onclose=()=>d.remove();
    this.root.append(d);
    const form=el("form");
    d.append(form);
    const fields = el("div",undefined,"service-fields");
    const prompt = el("p");
    const actions=el("div",undefined,"service-actions");
    form.append(el("span",bike,"eyebrow"),el("h2",title),fields,prompt,actions);
    const input=(label,type="number")=>{
      const wrap=el("label",label), node=el("input");
      node.type=type;
      node.required=true;
      if(type==="number") {node.min=1;node.max=9999999;node.step=1;}
      wrap.append(node); fields.append(wrap);
      return node;
    };
    let name,repeat,date,unit;
    if (create) {
      name=input("Task name","text");
      name.maxLength=80;
    } else if (correct) {
      fields.append(el("p","Rideet currently shows "+fmt(this.data.km)+". Enter the motorcycle’s actual reading. This changes Rideet’s estimate only."));
      unit=el("select");
      unit.append(new Option("Kilometres","km"),new Option("Miles","mi"));
      const wrap=el("label","Reading unit");
      wrap.append(unit);fields.append(wrap);
    } else fields.append(el("p",group.name+" · target "+fmt(event.target)));
    const km=input(create ? "First target (km)" : correct ? "Actual reading" : "Mileage at service (km)");
    if(create) {
      repeat=input("Repeat every (km) · leave blank for one time");
      repeat.required=false;
    } else if(!correct) {
      km.min=0;
      date=input("Service date and time (local)","datetime-local");
      const now=new Date();
      date.value=date.max=new Date(+now-now.getTimezoneOffset()*60000).toISOString().slice(0,16);
    }
    const review=el("button","Review","service-primary");
    const cancel=button("Cancel",()=>d.close());
    actions.append(cancel,review);
    let params;
    form.onsubmit=async e=>{
      e.preventDefault();
      if(!d.open || this.busy || key!==this.key || seq!==this.seq) return;
      if(!params) {
        const value=reading(km.value,unit?.value);
        const change={action,km:value,revision:correct?this.data.reading_version:this.data.revision};
        if(create) Object.assign(change,{name:name.value.trim(),repeat:Number(repeat.value)});
        if(event) Object.assign(change,{event_id:event.id,when:new Date(date.value).toISOString()});
        if(create && !change.name){prompt.textContent="Enter a task name.";return;}
        if(correct && value===this.data.km){prompt.textContent="The reading is unchanged.";return;}
        prompt.textContent=correct ? "Update Rideet from "+fmt(this.data.km)+" to "+fmt(value)+"?"+(unit.value==="mi"?" Converted from "+km.value+" mi.":"")
          : create ? "Create “"+change.name+"” at "+fmt(value)+(change.repeat ? ", repeating every "+fmt(change.repeat) : ", one time")+"?"
          : "Mark “"+group.name+"” (target "+fmt(event.target)+") complete at "+fmt(value)+" on "+new Date(change.when).toLocaleString()+"? This will not correct the odometer.";
        fields.hidden=true;
        params=change;
        review.textContent="Confirm in Rideet";
        cancel.textContent="Back";
        cancel.onclick=()=>{params=null;fields.hidden=false;prompt.textContent="";review.textContent="Review";cancel.textContent="Cancel";cancel.onclick=()=>d.close();};
        cancel.focus();
        return;
      }
      this.busy=true;
      cancel.disabled=review.disabled=true;
      d.oncancel=e=>e.preventDefault();
      review.textContent="Saving…";
      try {
        await this.request("rideet/maintenance_write",{...params,confirm:true});
        if (seq!==this.seq) return;
        d.close();
        this.filter=event?"completed":create&&this.data.km>params.km?"past":"upcoming";
        await this.fetch("Rideet accepted the change.");
      } catch(error) {
        if(seq!==this.seq)return;
        d.oncancel=null;
        prompt.textContent=error.message || "Save not confirmed. Check Rideet before retrying.";
        actions.replaceChildren(button("Close and refresh",()=>{d.close();this.fetch();}));
      } finally {this.busy=false;}
    };
    d.showModal();
  }
}
