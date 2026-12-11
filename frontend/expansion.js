(() => {
const q=s=>document.querySelector(s);
const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-")};
const fmt=v=>v==null?"—":/^\d{4}-\d{2}-\d{2}$/.test(String(v))?v.split("-").reverse().join("/"):String(v);
const status=(panel,msg)=>{msg&&notify(msg)};
const run=(panel,fn)=>async ev=>{try{await fn(ev)}catch(e){notify(e.message,true)}};
const data=f=>Object.fromEntries(new FormData(f));
const send=(path,method,payload)=>api(path,{method,body:JSON.stringify(payload)});
function rows(target,headers,items,values,actions){
 const el=q(target);el.replaceChildren();
 if(!items.length){el.textContent="Nenhum registro encontrado.";return}
 const t=document.createElement("table"),h=t.createTHead().insertRow();
 for(const label of [...headers,...(actions?["Ações"]:[])]){const th=document.createElement("th");th.textContent=label;h.append(th)}
 const body=t.createTBody();
 for(const item of items){const tr=body.insertRow();for(const value of values(item))tr.insertCell().textContent=fmt(value);
 if(actions){const td=tr.insertCell();for(const [label,fn] of actions(item)){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.onclick=fn;td.append(b)}}}
 el.append(t)
}
async function employees(){const list=await api("/api/employees");document.querySelectorAll(".exp-employee").forEach(el=>{const old=el.value;el.replaceChildren(new Option("Selecione funcionário",""));for(const e of list.filter(x=>x.active))el.add(new Option(e.name,e.id));el.value=old})}
async function balances(){const id=q("#exp-period").elements.employee_id.value;if(!id){q("#exp-balances").replaceChildren();return}const p=await api("/api/vacations/periods?employee_id="+encodeURIComponent(id));rows("#exp-balances",["Período","Direito","Usufruído","Reservado","Saldo","Disponível"],p,x=>[x.start_year+"-"+x.end_year,x.entitlement_days,x.used,x.reserved,x.balance,x.available],x=>[["Editar",()=>{const f=q("#exp-period");setForm(f,{id:x.id,employee_id:id,start_year:x.start_year,quantity:1});f.elements.quantity.readOnly=true;q("#exp-period-save").textContent="Salvar edição"}],["Excluir",remove("exp-vac","/api/vacations/periods/"+x.id,balances)]])}
const remove=(panel,path,reload)=>run(panel,async()=>{if(!confirm("Confirma o cancelamento deste registro?"))return;await api(path,{method:"DELETE"});await reload();status(panel,"Registro cancelado.")});
async function vacations(){const list=await api("/api/vacations");renderVacationPage(list)}
function renderVacationPage(list){
 const host=q("#exp-vac-list"),nav=q("#exp-vac-pagination");
 const unit=q("#owner-unit-select")?.value||"";
 if(host.dataset.unit!==unit){host.dataset.unit=unit;host.dataset.page="1"}
 const size=5,total=list.length,pages=Math.max(1,Math.ceil(total/size)),page=Math.max(1,Math.min(pages,Number(host.dataset.page)||1)),start=(page-1)*size;
 host.dataset.page=String(page);
 rows("#exp-vac-list",["Funcionário","Prevista","Dias","Usufruto","Final"],list.slice(start,start+size),x=>[x.employee,x.planned_start,x.requested_days,x.actual_start,x.end_date],x=>[["Editar",()=>setForm(q("#exp-vac-form"),x)],["Cancelar",remove("exp-vac","/api/vacations/"+x.id,async()=>{await vacations();await balances();await refresh()})]]);
 nav.replaceChildren();if(!total)return;
 const button=(label,target,disabled)=>{const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.disabled=disabled;b.onclick=()=>{if((q("#owner-unit-select")?.value||"")!==unit)return;host.dataset.page=String(target);renderVacationPage(list)};return b};
 const info=document.createElement("span");info.setAttribute("aria-live","polite");info.textContent="Exibindo "+(start+1)+"–"+Math.min(start+size,total)+" de "+total+" | Página "+page+" de "+pages;
 nav.append(button("Anterior",page-1,page===1),info,button("Próxima",page+1,page===pages));
}
async function licenses(){const list=await api("/api/licenses");rows("#exp-lic-list",["Funcionário","Documento","Início","Tipo","Dias","Retorno"],list,x=>[x.employee,x.certificate_date,x.start_date,x.kind,x.days,x.expected_return],x=>[["Editar",()=>{const known=["MÉDICA","PRÊMIO","NOJO","GALA"].includes(x.kind);setForm(q("#exp-lic-form"),{...x,kind:known?x.kind:"OUTRA",other_kind:known?"":x.kind});returnPreview()}],["Cancelar",remove("exp-lic","/api/licenses/"+x.id,async()=>{await licenses();await refresh()})]])}
function bindForm(id,panel,fn){q(id).addEventListener("submit",run(panel,async e=>{e.preventDefault();await fn(e.currentTarget)}))}
bindForm("#exp-period","exp-vac",async f=>{const v=data(f);await send("/api/vacations/periods"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{employee_id:+v.employee_id,start_year:+v.start_year,quantity:+v.quantity});f.reset();await balances();status("exp-vac","Período salvo.")});
q("#exp-period").addEventListener("reset",()=>{q("#exp-period").elements.id.value="";q("#exp-period").elements.quantity.readOnly=false;q("#exp-period-save").textContent="Cadastrar períodos";queueMicrotask(()=>balances().catch(e=>status("exp-vac",e.message)))});
q("#exp-period").elements.employee_id.onchange=run("exp-vac",async()=>{q("#exp-period").elements.id.value="";q("#exp-period").elements.quantity.readOnly=false;q("#exp-period-save").textContent="Cadastrar períodos";await balances()});
bindForm("#exp-vac-form","exp-vac",async f=>{const v=data(f);await send("/api/vacations"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{employee_id:+v.employee_id,planned_start:v.planned_start,requested_days:+v.requested_days,actual_start:v.actual_start||null});f.reset();await vacations();await balances();await refresh();status("exp-vac","Férias salvas.")});
function returnPreview(){const v=data(q("#exp-lic-form"));const d=new Date(v.start_date+"T12:00:00Z");d.setUTCDate(d.getUTCDate()+Number(v.days));q("#exp-return").value=Number.isFinite(d.getTime())&&v.days?d.toLocaleDateString("pt-BR",{timeZone:"UTC"}):"—";q("#exp-lic-form").elements.other_kind.disabled=v.kind!=="OUTRA";q("#exp-lic-form").elements.start_date.min=v.certificate_date||""}
q("#exp-lic-form").addEventListener("input",returnPreview);
for(const id of ["#exp-vac-form","#exp-lic-form","#exp-notice-form"])q(id).addEventListener("reset",()=>{q(id).elements.id.value="";if(id==="#exp-lic-form")queueMicrotask(returnPreview)});
bindForm("#exp-lic-form","exp-lic",async f=>{const v=data(f);await send("/api/licenses"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{employee_id:+v.employee_id,certificate_date:v.certificate_date||null,start_date:v.start_date,kind:v.kind,other_kind:v.other_kind||null,days:+v.days});f.reset();returnPreview();await licenses();await refresh();status("exp-lic","Licença salva.")});
const labels={ferias:"FÉRIAS",folgas:"FOLGAS",licencas:"LICENÇAS"};
const reportQuery=()=>new URLSearchParams(data(q("#exp-rep-form"))).toString();
async function reports(){
 const r=await api("/api/expanded-reports?"+reportQuery()),host=q("#exp-report-list");host.replaceChildren();
 const grouped=new Map();for(const x of r.folgas){if(!grouped.has(x.employee_id))grouped.set(x.employee_id,{name:x.funcionario,dates:[]});grouped.get(x.employee_id).dates.push(fmt(x.data_inicio)+(x.quantidade===0.5?" (½)":""))}
 const sections=[["FOLGAS",["Nome","Datas de usufruto"],[...grouped.values()].sort((a,b)=>a.name.localeCompare(b.name,"pt-BR")),x=>[x.name,x.dates.join(", ")]]];
 for(const key of ["ferias","licencas"])sections.push([labels[key],["Nome","Data inicial","Data final"],r[key].sort((a,b)=>a.funcionario.localeCompare(b.funcionario,"pt-BR")||a.data_inicio.localeCompare(b.data_inicio)),x=>[x.funcionario,x.data_inicio,key==="ferias"?x.data_final:previousDay(x.retorno_previsto)]]);
 sections.forEach(([label,headers,items,values],i)=>{const h=document.createElement("h3"),div=document.createElement("div");h.textContent=label;div.id="exp-report-section-"+i;host.append(h,div);rows("#"+div.id,headers,items,values)});
}
function previousDay(value){const d=new Date(value+"T12:00:00Z");d.setUTCDate(d.getUTCDate()-1);return d.toISOString().slice(0,10)}
bindForm("#exp-rep-form","exp-rep",reports);
document.querySelectorAll("[data-export]").forEach(b=>b.onclick=()=>{if(q("#exp-rep-form").reportValidity())location.href="/api/expanded-reports/export/"+b.dataset.export+"?"+reportQuery()});
let events=[];
const colors={FERIAS:"#2789d9",FOLGAS:"#159c91",LICENCAS:"#d05a56",ANIVERSARIO:"#9762cc",AVISO:"#b8860b",LEMBRETE:"#b8860b"};
const agendaColors={COMEMORATIVA:"#2563eb",ANIVERSARIO:"#db2777",AVISO:"#ea580c",LEMBRETE:"#0d9488"};
const agendaLabels={COMEMORATIVA:"Datas comemorativas",ANIVERSARIO:"Aniversários",AVISO:"Avisos",LEMBRETE:"Lembretes"};
const agendaFilters=new Set(Object.keys(agendaLabels));
let selectedDay="",agendaRequest=0;
const visibleEvents=()=>events.filter(e=>agendaFilters.has(e.kind));
const agendaForm=q("#exp-notice-form");
function openAgenda(e){agendaForm.reset();agendaForm.elements.event_date.value=selectedDay||today();if(e)setForm(agendaForm,{...e,event_date:e.start});agendaForm.classList.remove("hidden");agendaForm.elements.title.focus()}
function agendaItem(e,actions){const row=document.createElement("article");row.className="agenda-event";row.style.setProperty("--event-color",agendaColors[e.kind]);const date=document.createElement("button");date.type="button";date.className="agenda-date secondary";date.textContent=e.start.slice(8,10);date.onclick=()=>dayEvents(e.start);const info=document.createElement("div");const title=document.createElement("strong");title.textContent=e.title;const label=document.createElement("small");label.textContent=agendaLabels[e.kind];info.append(title,label);if(e.description){const p=document.createElement("p");p.textContent=e.description;info.append(p)}row.append(date,info);if(actions&&e.editable&&window.__role==="admin"){for(const [label,fn] of [["Editar",()=>openAgenda(e)],["Excluir",remove("exp-cal","/api/expanded-calendar/notices/"+e.id,async()=>{await calendar();await refresh()})]]){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.onclick=fn;row.append(b)}}return row}
function dayEvents(day){selectedDay=day;document.querySelectorAll("#exp-calendar-grid button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.day===day)));q("#exp-day-title").textContent="Eventos de "+fmt(day);const host=q("#exp-day-events");host.replaceChildren();const list=visibleEvents().filter(e=>e.start===day);if(!list.length)host.textContent="Nenhum evento nesta data.";else list.forEach(e=>host.append(agendaItem(e,true)))}
function renderAgenda(){const [year,month]=q("#exp-month").value.split("-").map(Number),prefix=q("#exp-month").value;const grid=q("#exp-calendar-grid");grid.replaceChildren();for(const label of ["DOM","SEG","TER","QUA","QUI","SEX","SÁB"]){const span=document.createElement("strong");span.textContent=label;grid.append(span)}for(let i=0;i<new Date(year,month-1,1).getDay();i++)grid.append(document.createElement("span"));for(let d=1;d<=new Date(year,month,0).getDate();d++){const day=prefix+"-"+String(d).padStart(2,"0"),b=document.createElement("button");b.type="button";b.className="agenda-day secondary";b.dataset.day=day;b.setAttribute("aria-label",fmt(day));if(day===today())b.classList.add("agenda-today");const number=document.createElement("span");number.textContent=d;b.append(number);for(const kind of new Set(visibleEvents().filter(e=>e.start===day).map(e=>e.kind))){const dot=document.createElement("span");dot.className="agenda-dot";dot.style.background=agendaColors[kind];dot.title=agendaLabels[kind];b.append(dot)}b.onclick=()=>dayEvents(day);grid.append(b)}dayEvents(selectedDay.startsWith(prefix)?selectedDay:today().startsWith(prefix)?today():prefix+"-01");const upcoming=q("#agenda-upcoming");upcoming.replaceChildren();const list=visibleEvents().filter(e=>e.start>=today());if(!list.length)upcoming.textContent="Nenhum próximo evento neste mês.";else list.forEach(e=>upcoming.append(agendaItem(e,false)))}
async function calendar(){const request=++agendaRequest;const [year,month]=q("#exp-month").value.split("-").map(Number);events=[];renderAgenda();agendaForm.classList.add("hidden");const r=await api("/api/expanded-calendar?year="+year+"&month="+month);if(request!==agendaRequest)return;events=r.events;renderAgenda()}
for(const [kind,label] of Object.entries(agendaLabels)){const el=document.createElement("label"),check=document.createElement("input");check.type="checkbox";check.checked=true;check.onchange=()=>{if(check.checked)agendaFilters.add(kind);else agendaFilters.delete(kind);renderAgenda()};el.style.color=agendaColors[kind];el.append(check,document.createTextNode(label));q("#exp-calendar-legend").append(el)}
function shiftMonth(delta){const [y,m]=q("#exp-month").value.split("-").map(Number),d=new Date(y,m-1+delta,1);q("#exp-month").value=d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0");return calendar()}
q("#agenda-prev").onclick=run("exp-cal",()=>shiftMonth(-1));q("#agenda-next").onclick=run("exp-cal",()=>shiftMonth(1));q("#agenda-today").onclick=run("exp-cal",()=>{selectedDay=today();q("#exp-month").value=today().slice(0,7);return calendar()});q("#exp-month").onchange=run("exp-cal",calendar);
q("#agenda-new").onclick=()=>openAgenda();q("#agenda-cancel").onclick=()=>{agendaForm.reset();agendaForm.classList.add("hidden")};
bindForm("#exp-notice-form","exp-cal",async f=>{const v=data(f);await send("/api/expanded-calendar/notices"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{event_date:v.event_date,title:v.title,kind:v.kind,description:v.description||null});selectedDay=v.event_date;q("#exp-month").value=v.event_date.slice(0,7);await calendar();await refresh();status("exp-cal","Evento salvo.")});
q("#exp-month").value=today().slice(0,7);q("#exp-rep-form").elements.reference.value=today();returnPreview();
const loaders={"exp-vac":async()=>{await employees();await balances();await vacations()},"exp-lic":async()=>{await employees();await licenses()},"exp-rep":reports,"exp-cal":calendar};
for(const [panel,load] of Object.entries(loaders))document.querySelector('[data-panel="'+panel+'"]').addEventListener("click",run(panel,async()=>{status(panel,"");await load()}));
})();
