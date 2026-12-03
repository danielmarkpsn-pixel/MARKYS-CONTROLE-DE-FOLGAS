(() => {
const q=s=>document.querySelector(s);
const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-")};
const fmt=v=>v==null?"—":/^\d{4}-\d{2}-\d{2}$/.test(String(v))?v.split("-").reverse().join("/"):String(v);
const status=(panel,msg)=>{q("#"+panel+" .exp-status").textContent=msg};
const run=(panel,fn)=>async ev=>{try{await fn(ev)}catch(e){status(panel,e.message)}};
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
async function balances(){const id=q("#exp-period").elements.employee_id.value;if(!id){q("#exp-balances").replaceChildren();return}const p=await api("/api/vacations/periods?employee_id="+encodeURIComponent(id));rows("#exp-balances",["Período","Direito","Usufruído","Reservado","Saldo","Disponível"],p,x=>[x.start_year+"-"+x.end_year,x.entitlement_days,x.used,x.reserved,x.balance,x.available])}
const remove=(panel,path,reload)=>run(panel,async()=>{if(!confirm("Confirma o cancelamento deste registro?"))return;await api(path,{method:"DELETE"});await reload();status(panel,"Registro cancelado.")});
async function vacations(){const list=await api("/api/vacations");rows("#exp-vac-list",["Funcionário","Prevista","Dias","Usufruto","Final"],list,x=>[x.employee,x.planned_start,x.requested_days,x.actual_start,x.end_date],x=>[["Editar",()=>setForm(q("#exp-vac-form"),x)],["Cancelar",remove("exp-vac","/api/vacations/"+x.id,async()=>{await vacations();await balances();await refresh()})]])}
async function licenses(){const list=await api("/api/licenses");rows("#exp-lic-list",["Funcionário","Atestado","Início","Tipo","Dias","Retorno"],list,x=>[x.employee,x.certificate_date,x.start_date,x.kind,x.days,x.expected_return],x=>[["Editar",()=>{const known=["MÉDICA","PRÊMIO","NOJO","GALA"].includes(x.kind);setForm(q("#exp-lic-form"),{...x,kind:known?x.kind:"OUTRA",other_kind:known?"":x.kind});returnPreview()}],["Cancelar",remove("exp-lic","/api/licenses/"+x.id,async()=>{await licenses();await refresh()})]])}
function bindForm(id,panel,fn){q(id).addEventListener("submit",run(panel,async e=>{e.preventDefault();await fn(e.currentTarget)}))}
bindForm("#exp-period","exp-vac",async f=>{const v=data(f);await send("/api/vacations/periods","POST",{employee_id:+v.employee_id,start_year:+v.start_year,quantity:+v.quantity});await balances();status("exp-vac","Períodos cadastrados.")});
q("#exp-period").elements.employee_id.onchange=run("exp-vac",balances);
bindForm("#exp-vac-form","exp-vac",async f=>{const v=data(f);await send("/api/vacations"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{employee_id:+v.employee_id,planned_start:v.planned_start,requested_days:+v.requested_days,actual_start:v.actual_start||null});f.reset();await vacations();await balances();await refresh();status("exp-vac","Férias salvas.")});
function returnPreview(){const v=data(q("#exp-lic-form"));const d=new Date(v.start_date+"T12:00:00Z");d.setUTCDate(d.getUTCDate()+Number(v.days));q("#exp-return").textContent=Number.isFinite(d.getTime())&&v.days?d.toLocaleDateString("pt-BR",{timeZone:"UTC"}):"—";q("#exp-lic-form").elements.other_kind.disabled=v.kind!=="OUTRA"}
q("#exp-lic-form").addEventListener("input",returnPreview);
bindForm("#exp-lic-form","exp-lic",async f=>{const v=data(f);await send("/api/licenses"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{employee_id:+v.employee_id,certificate_date:v.certificate_date||null,start_date:v.start_date,kind:v.kind,other_kind:v.other_kind||null,days:+v.days});f.reset();returnPreview();await licenses();await refresh();status("exp-lic","Licença salva.")});
const labels={ferias:"FÉRIAS",folgas:"FOLGAS",licencas:"LICENÇAS"};
const reportQuery=()=>new URLSearchParams(data(q("#exp-rep-form"))).toString();
async function reports(){const r=await api("/api/expanded-reports?"+reportQuery());const el=q("#exp-report-list");el.replaceChildren();for(const key of Object.keys(labels)){const h=document.createElement("h3");h.textContent=labels[key]+" — "+r[key].length;el.append(h);const div=document.createElement("div");div.id="exp-report-"+key;div.className="table-wrap";el.append(div);const fields=Object.keys(r[key][0]||{}).filter(k=>k!=="id");rows("#"+div.id,fields.map(k=>({funcionario:"Funcionário",quantidade_periodos:"Qtd. períodos",periodos:"Períodos",periodos_solicitados:"Períodos solicitados",situacao:"Situação",data_usufruto:"Data de usufruto",data_solicitacao:"Data da solicitação"}[k]||k.replaceAll("_"," "))),r[key],x=>fields.map(k=>x[k]))}}
bindForm("#exp-rep-form","exp-rep",reports);
document.querySelectorAll("[data-export]").forEach(b=>b.onclick=()=>{if(q("#exp-rep-form").reportValidity())location.href="/api/expanded-reports/export/"+b.dataset.export+"?"+reportQuery()});
let events=[];
const colors={FERIAS:"#2789d9",FOLGAS:"#159c91",LICENCAS:"#d05a56",ANIVERSARIO:"#9762cc",AVISO:"#b8860b",LEMBRETE:"#b8860b"};
function dayEvents(day){document.querySelectorAll("#exp-calendar-grid button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.day===day)));q("#exp-day-title").textContent="Eventos de "+fmt(day);q("#exp-notice-form").reset();q("#exp-notice-form").elements.event_date.value=day;rows("#exp-day-events",["Tipo","Título","Início","Fim","Detalhes"],events.filter(e=>e.start<=day&&e.end>=day),e=>[e.kind,e.title,e.start,e.end,e.description||e.detail||e.status],e=>e.editable?[["Editar",()=>setForm(q("#exp-notice-form"),{...e,event_date:e.start})],["Excluir",remove("exp-cal","/api/expanded-calendar/notices/"+e.id,async()=>{await calendar();await refresh()})]]:[])}
async function calendar(){const [year,month]=q("#exp-month").value.split("-").map(Number);const r=await api("/api/expanded-calendar?year="+year+"&month="+month);events=r.events;const grid=q("#exp-calendar-grid");grid.replaceChildren();for(const label of ["DOM","SEG","TER","QUA","QUI","SEX","SÁB"]){const span=document.createElement("strong");span.textContent=label;grid.append(span)}const offset=new Date(year,month-1,1).getDay();for(let i=0;i<offset;i++)grid.append(document.createElement("span"));for(let d=1;d<=new Date(year,month,0).getDate();d++){const day=r.start.slice(0,8)+String(d).padStart(2,"0");const b=document.createElement("button");b.type="button";b.className="secondary";b.style.minHeight="55px";b.dataset.day=day;b.setAttribute("aria-label",fmt(day));b.textContent=d;const matches=events.filter(e=>e.start<=day&&e.end>=day);for(const kind of new Set(matches.map(e=>e.kind))){const dot=document.createElement("span");dot.textContent=" ●";dot.style.color=colors[kind]||"#159c91";dot.title=kind;b.append(dot)}b.onclick=()=>dayEvents(day);grid.append(b)}dayEvents(today().startsWith(r.start.slice(0,7))?today():r.start)}
const legend=q("#exp-calendar-legend");for(const [kind,label] of Object.entries({FERIAS:"Férias",FOLGAS:"Folgas",LICENCAS:"Licenças",ANIVERSARIO:"Aniversários",AVISO:"Avisos",LEMBRETE:"Lembretes"})){const span=document.createElement("span");const dot=document.createElement("strong");dot.style.color=colors[kind];dot.textContent="● ";span.append(dot,document.createTextNode(label));legend.append(span)}
q("#exp-month").onchange=run("exp-cal",calendar);
bindForm("#exp-notice-form","exp-cal",async f=>{const v=data(f);await send("/api/expanded-calendar/notices"+(v.id?"/"+v.id:""),v.id?"PUT":"POST",{event_date:v.event_date,title:v.title,kind:v.kind,description:v.description||null});await calendar();await refresh();status("exp-cal","Aviso salvo.")});
q("#exp-month").value=today().slice(0,7);q("#exp-rep-form").elements.reference.value=today();returnPreview();
const loaders={"exp-vac":async()=>{await employees();await balances();await vacations()},"exp-lic":async()=>{await employees();await licenses()},"exp-rep":reports,"exp-cal":calendar};
for(const [panel,load] of Object.entries(loaders))document.querySelector('[data-panel="'+panel+'"]').addEventListener("click",run(panel,async()=>{status(panel,"");await load()}));
})();
