const fmt = value => Number.isFinite(value) ? value.toLocaleString() + " km" : "Unknown";
const months = n => n + (n === 1 ? " month" : " months");
const monthNumber = value => Number(value.slice(0,4))*12 + Number(value.slice(5));
const monthFormat = new Intl.DateTimeFormat(undefined,{month:"long",year:"numeric",timeZone:"UTC"});
const monthLabel = value => monthFormat.format(new Date(value+"-01T00:00:00Z"));
const targetLabel = event => event.month ? monthLabel(event.month) : fmt(event.target);
function remaining(event, km, current) {
  if (event.month && current) return monthNumber(event.month)-monthNumber(current);
  return Number.isFinite(event.target) && Number.isFinite(km) ? event.target-km : null;
}
function compareTargets(a,b) {
  if (a.month && b.month) return a.month.localeCompare(b.month);
  if (a.month || b.month) return a.month ? -1 : 1;
  return a.target - b.target;
}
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

export function slices(group, km, current) {
  const parts = { upcoming: [], past: [], completed: [] };
  for (const event of group.events) {
    if (event.skipped) continue;
    if (event.done) parts.completed.push(event);
    else if (remaining(event,km,current) < 0) parts.past.push(event);
    else parts.upcoming.push(event);
  }
  parts.upcoming.sort(compareTargets);
  parts.past.sort((a,b) => compareTargets(b,a));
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
    else odo.append(el("small","Distance unavailable. Open mileage targets are unclassified."));
    bar.append(odo);
    if (can_write) {
      if (this.data.reading_version) bar.append(button("Correct reading",()=>this.edit("correct")));
      bar.append(button("+ Add task",()=>this.edit("create"),"service-primary"));
    }
    root.append(bar);
    const entries = groups.map(group=>({group,...slices(group,km,this.data.current_month)}));
    const filters = {upcoming:km == null ? "Open" : "Upcoming",past:"Past target",completed:"Completed"};
    const active = this.filter ||= Object.keys(filters).find(f=>entries.some(x=>x[f].length)) || "upcoming";
    const tabs = el("div",undefined,"service-filters");
    for (const [id,label] of Object.entries(filters)) {
      const count = entries.filter(x=>x[id].length).length;
      const b = button(label+" · "+count,()=>{this.filter=id; this.render();});
      b.setAttribute("aria-pressed",String(active === id));
      tabs.append(b);
    }
    root.append(tabs);
    const visible = entries.filter(x=>x[active].length);
    visible.sort((a,b)=>compareTargets(a[active][0],b[active][0])*(active==="upcoming"?1:-1));
    if (!visible.length) root.append(el("p","No schedules in this view.","hint"));
    for (const item of visible) {
      const {group} = item;
      const rows = item[active];
      const card = el("article",undefined,"service-card");
      const title = el("div");
      const interval = group.repeat_months ? months(group.repeat_months) : group.repeat ? fmt(group.repeat) : null;
      title.append(el("h3",group.name),el("small",interval ? "Every "+interval : "Single service"));
      const target = el("div");
      const action = el("div");
      const select = el("select");
      select.setAttribute("aria-label",group.name+" service target");
      rows.forEach((event,i)=>select.append(new Option(targetLabel(event),String(i))));
      const change = () => {
        const event = rows[Number(select.value)];
        const delta = remaining(event,km,this.data.current_month);
        const format = event.month ? months : fmt;
        const text = event.done ? "Completed "+(event.at ? this.panel._format(event.at) : "")+" · "+fmt(event.km)
          : delta === null ? "Service target" : delta < 0 ? format(-delta)+" past target"
          : delta === 0 ? (event.month ? "Due this month" : "Due now") : format(delta)+" remaining";
        target.replaceChildren(rows.length>1 ? select : el("strong",targetLabel(event)), el("small",text,delta<0 && !event.done ? "late":""));
        action.replaceChildren();
        if (!event.done && can_write && (event.month || Number.isFinite(event.target))) action.append(button("Complete",()=>this.edit("complete",group,event)));
      };
      select.onchange=change;
      change();
      card.append(title,target,action);
      root.append(card);
    }
    root.append(el("p","Counts show schedules. Choose a target to see another occurrence. Changes sync to the Rideet app.","hint"));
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
    let name,repeat,date,unit,schedule,month,interval;
    if (create) {
      name=input("Task name","text");
      name.maxLength=80;
      if (this.data.registration_month) {
        schedule=el("select");
        schedule.append(new Option("Mileage","km"),new Option("Calendar month","month"));
        const wrap=el("label","Schedule by");
        wrap.append(schedule);fields.append(wrap);
      } else fields.append(el("small","Calendar tasks need a registration date in Rideet."));
    } else if (correct) {
      fields.append(el("p","Rideet currently shows "+fmt(this.data.km)+". Enter the motorcycle’s actual reading. This changes Rideet’s estimate only."));
      unit=el("select");
      unit.append(new Option("Kilometres","km"),new Option("Miles","mi"));
      const wrap=el("label","Reading unit");
      wrap.append(unit);fields.append(wrap);
    } else fields.append(el("p",group.name+" · target "+targetLabel(event)));
    const km=input(create ? "First target (km)" : correct ? "Actual reading" : "Mileage at service (km)");
    if(create) {
      repeat=input("Repeat every (km) · leave blank for one time");
      repeat.required=false;
      if(schedule) {
        month=input("First due month","month");
        month.min=this.data.registration_month;
        month.placeholder="YYYY-MM";
        month.pattern="[1-9][0-9]{3}-(0[1-9]|1[0-2])";
        interval=input("Repeat every (months) · leave blank for one time");
        interval.required=false;
        interval.max=240;
        schedule.onchange=()=>{
          const calendar=schedule.value==="month";
          for(const node of [km,repeat]) node.parentElement.hidden=node.disabled=calendar;
          for(const node of [month,interval]) node.parentElement.hidden=node.disabled=!calendar;
        };
        schedule.onchange();
      }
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
        const calendar=schedule?.value==="month";
        const change={action,revision:correct?this.data.reading_version:this.data.revision};
        if(calendar) change.month=month.value;
        else change.km=value;
        if(create) Object.assign(change,{name:name.value.trim(),repeat:Number(calendar?interval.value:repeat.value)});
        if(event) Object.assign(change,{event_id:event.id,when:new Date(date.value).toISOString()});
        if(create && !change.name){prompt.textContent="Enter a task name.";return;}
        if(correct && value===this.data.km){prompt.textContent="The reading is unchanged.";return;}
        prompt.textContent=correct ? "Update Rideet from "+fmt(this.data.km)+" to "+fmt(value)+"?"+(unit.value==="mi"?" Converted from "+km.value+" mi.":"")
          : create ? "Create “"+change.name+"” "+(calendar?"in "+monthLabel(change.month):"at "+fmt(value))+
            (change.repeat ? ", repeating every "+(calendar?months:fmt)(change.repeat) : ", one time")+"?"
          : "Mark “"+group.name+"” (target "+targetLabel(event)+") complete at "+fmt(value)+" on "+new Date(change.when).toLocaleString()+"? This will not correct the odometer.";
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
        const past=params.month ? params.month<this.data.current_month : this.data.km>params.km;
        this.filter=event?"completed":create&&past?"past":"upcoming";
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
