function notify(message,error=false){const el=document.createElement("div");el.className="markys-toast"+(error?" error-toast":"");el.setAttribute("role",error?"alert":"status");el.textContent=String(message);document.body.append(el);setTimeout(()=>el.remove(),3500)}
const canOperate = () => ["admin","usuario"].includes(window.__role);
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path, options={}) {
  const response = await fetch(path, {credentials:"same-origin", cache:"no-store", ...options,
    headers:{"Content-Type":"application/json", ...(options.headers||{})}});
  const data = response.headers.get("content-type")?.includes("application/json") ? await response.json() : null;
  if (!response.ok) throw new Error(data?.detail || "Falha na solicitação");
  return data;
}
function table(target, headers, rows) {
  const container=$(target);
  if(!container) return;
  const head=headers.map(h=>"<th>"+esc(h)+"</th>").join("");
  const formatCell=v=>{const s=String(v??"");const m=s.match(/^(\\d{4})-(\\d{2})-(\\d{2})(?:T.*)?$/);return m?m[3]+"/"+m[2]+"/"+m[1]:s};
  const body=rows.map(r=>"<tr>"+r.map(v=>"<td>"+esc(formatCell(v))+"</td>").join("")+"</tr>").join("");
  container.innerHTML=rows.length ? "<table><thead><tr>"+head+"</tr></thead><tbody>"+body+"</tbody></table>" : '<div class="empty">Nenhum registro encontrado.</div>';
}
function fillSelect(selector, items, label, emptyLabel="Selecione") {
  const el=$(selector); if(!el) return;
  const old=el.value;
  el.innerHTML='<option value="">'+esc(emptyLabel)+'</option>'+items.map(x=>'<option value="'+esc(x.id)+'">'+esc(label(x))+'</option>').join("");
  if(old) el.value=old;
}
function fillDatalist(selector, values) {
  const el=$(selector); if(!el) return;
  el.innerHTML=[...new Set(values.filter(Boolean))].map(v=>'<option value="'+esc(v)+'"></option>').join("");
}
function setForm(form, values) {
  for(const field of form.elements) {
    if(!field.name || !(field.name in values)) continue;
    const value=values[field.name];
    field.value=value == null ? "" : String(value);
  }
}
function setHomePanel(){document.querySelectorAll(".tab,.panel").forEach(x=>x.classList.remove("active"));const homeTab=document.querySelector('.tab[data-panel="dashboard"]');if(homeTab)homeTab.classList.add("active");$("#dashboard")?.classList.add("active");}
function clearEmployeeForm() {
  $("#employee-form").reset(); $("#employee-id").value="";
  $("#employee-save").textContent="Cadastrar funcionário";
  $("#employee-cancel-edit")?.classList.add("hidden");
}
async function boot() {
  const playState=await api("/api/auth/status");
  document.body.classList.toggle("play-only",playState.role==="play");
  if(playState.authenticated&&playState.role==="play"){
    window.__username="jogador";window.__role="play";
    $("#unit-setup-panel")?.classList.add("hidden");
    $("#login-panel").classList.add("hidden");
    $("#app-content").classList.remove("hidden");
    $("#logout").classList.remove("hidden");
    $("#status").textContent="jogador";
    document.querySelectorAll(".tab,.panel").forEach(x=>x.classList.remove("active"));
    document.querySelector('[data-panel="play"]')?.click();
    $("#play").classList.add("active");
    return;
  }
  const unit=await api("/api/unit");
  const unitPanel=$("#unit-setup-panel");
  const loginPanel=$("#login-panel");
  const appContent=$("#app-content");
  if(!unit.configured) {
    unitPanel?.classList.remove("hidden");
    loginPanel?.classList.add("hidden");
    appContent?.classList.add("hidden");
    $("#logout")?.classList.add("hidden");
    $("#status").textContent="Identifique esta unidade";
    return;
  }
  unitPanel?.classList.add("hidden");
  const state=await api("/api/auth/status");
  window.__username=state.username; window.__role=state.role;
  if(!state.authenticated || state.role!=="admin"){for(const id of ["security-sessions","security-events"]){const el=document.getElementById(id);if(el)el.replaceChildren();}}
  $("#login-panel").classList.toggle("hidden",state.authenticated);
  $("#app-content").classList.toggle("hidden",!state.authenticated);
  $("#logout").classList.toggle("hidden",!state.authenticated);
  $("#status").textContent=state.authenticated ? state.username : "Acesso restrito";
  const dashboardUnit=$("#dashboard-unit-label"); if(dashboardUnit) dashboardUnit.textContent=unit.name;
  
  document.querySelectorAll(".admin-only").forEach(el=>el.classList.toggle("hidden",!canOperate()));
  document.querySelectorAll(".owner-only").forEach(el=>el.classList.toggle("hidden",state.role!=="admin"));
  if(state.authenticated) {
    if(state.role==="admin"){
      const units=await api("/api/admin/units");
      const options='<option value="">Selecione uma unidade</option>'+units.filter(u=>u.active).map(u=>'<option value="'+esc(u.id)+'">'+esc(u.name)+'</option>').join("");
      $("#owner-unit-select").innerHTML=options;
      $("#account-unit").innerHTML=options;
      $("#owner-unit-select").value=unit.id||"";
      if(!unit.id && units.some(u=>u.active)){
        await api("/api/admin/select-unit",{method:"POST",body:JSON.stringify({unit_id:units.find(u=>u.active).id})});
        return boot();
      }
    }
    setEmployeeMode(false); resetBatch(); $("#batch-file").value=""; setHomePanel(); await refresh();
  }
}
let dashboardVersion=0;
async function refreshDashboard(){
 if(window.__role==="play")return;
 const token=++dashboardVersion;
 try {
  const now=new Date();const today=[now.getFullYear(),String(now.getMonth()+1).padStart(2,"0"),String(now.getDate()).padStart(2,"0")].join("-");
  const [employees,dashboardHistory]=await Promise.all([api("/api/employees"),api("/api/history?year="+now.getFullYear()+"&month="+(now.getMonth()+1))]);
  if(token!==dashboardVersion||!window.__username)return;
  const todays=dashboardHistory.filter(h=>h.leave_date===today);
  const offIds=new Set(todays.map(h=>Number(h.employee_id)));
  $("#metric-total").textContent=employees.length;
  $("#metric-active").textContent=employees.filter(e=>e.active&&!offIds.has(Number(e.id))).length;
  $("#metric-month").textContent=dashboardHistory.filter(h=>String(h.leave_date).startsWith(today.slice(0,7))).length;
  if($("#today-leaves"))$("#today-leaves").innerHTML=todays.length?todays.map(x=>'<article class="person-row"><span class="person-avatar">'+esc((x.employee||"?").trim().charAt(0).toUpperCase())+'</span><div><strong>'+esc(x.employee)+'</strong><small>'+esc(x.category||"Equipe")+' · '+esc(x.shift||"Folga")+'</small></div><span class="person-tag">De folga</span></article>').join(""):'<div class="dashboard-empty"><strong>Nenhuma folga programada para hoje</strong><p>Todos os funcionários estão disponíveis.</p></div>';
  try {
    const daily=await api("/api/expanded-dashboard?reference="+encodeURIComponent(today));
    if(token!==dashboardVersion||!window.__username)return;
    $("#metric-active").textContent=daily.available;
    const renderDaily=(selector,rows,tag,empty,detail)=> {
      const el=$(selector); if(!el)return;
      el.innerHTML=rows.length?rows.map(x=>'<article class="person-row"><span class="person-avatar">'+esc((x.employee||"?").charAt(0))+'</span><div><strong>'+esc(x.employee)+'</strong><small>'+esc(x.category||"Equipe")+' · '+esc(detail(x))+'</small></div><span class="person-tag">'+esc(tag)+'</span></article>').join(""):'<div class="dashboard-empty"><strong>'+esc(empty)+'</strong></div>';
    };
    const brDate=d=>String(d||"").split("-").reverse().join("/");
    renderDaily("#today-vacations",daily.vacations,"De férias","Nenhum funcionário de férias hoje.",x=>"Até "+brDate(x.end));
    renderDaily("#today-licenses",daily.licenses,"De licença","Nenhum funcionário de licença hoje.",x=>"Retorno: "+brDate(x.expected_return));
    $("#today-notices").innerHTML=daily.notices.length?daily.notices.map(n=>'<article class="person-row"><div><strong>'+esc(n.title)+'</strong><small>'+esc(n.kind+' · '+String(n.event_date||'').split('-').reverse().join('/'))+'</small><p>'+esc(n.description||"")+'</p></div></article>').join(""):'<div class="dashboard-empty"><strong>Nenhum aviso ou lembrete neste mês.</strong></div>';
    if(!todays.length) $("#today-leaves").innerHTML='<div class="dashboard-empty"><strong>Nenhuma folga programada para hoje.</strong></div>';
  } catch(error) {
    if(token!==dashboardVersion||!window.__username)return;
    $("#metric-active").textContent="—";
    for(const selector of ["#today-vacations","#today-licenses","#today-notices"]) if($(selector))$(selector).textContent="Não foi possível carregar os dados.";
  }
  const birthdays=employees.filter(e=>e.active&&e.birth_date&&e.birth_date.slice(5)===today.slice(5)).sort((a,b)=>a.name.localeCompare(b.name,"pt-BR"));
  if($("#today-birthdays"))$("#today-birthdays").innerHTML=birthdays.length?birthdays.map(x=>'<article class="person-row birthday-row"><span class="person-avatar birthday-avatar">🎉</span><div><strong>'+esc(x.name)+'</strong><small>'+esc(x.category||"Nossa equipe")+'</small><p class="birthday-message">🎂 Parabéns pelo seu dia! Que seu novo ciclo seja repleto de saúde, alegria e conquistas!</p></div></article>').join(""):'<div class="dashboard-empty"><strong>Nenhum aniversariante hoje</strong></div>';

 } catch(error){
 if(token!==dashboardVersion||!window.__username)return;
 for(const id of ["#metric-total","#metric-active","#metric-month"]) if($(id))$(id).textContent="—";
 for(const id of ["#today-leaves","#today-birthdays","#today-vacations","#today-licenses","#today-notices"]) if($(id))$(id).textContent="Não foi possível atualizar os dados.";
 }
}
function dashboardVisible(){return !!window.__username&&$("#dashboard")?.classList.contains("active")&&!document.hidden}
document.addEventListener("visibilitychange",()=>{if(dashboardVisible())refreshDashboard()});
setInterval(()=>{if(dashboardVisible())refreshDashboard()},60000);
async function refresh() {
 if(window.__role==="play")return;
 try {
  const [employees,types,grants,balances,history,limits,lookups]=await Promise.all([
   api("/api/employees"),api("/api/leave-types"),api("/api/grants"),api("/api/balances"),
   api("/api/history"+(()=>{const f=Object.fromEntries(new FormData($("#history-filter")).entries());const q=new URLSearchParams(Object.entries(f).filter(([k,v])=>v));return q.toString()?"?"+q.toString():""})()),
   api("/api/limits"),api("/api/lookups")]);
  window.__employees=employees;
  table("#type-list",["ID","Tipo","Validade (dias)","Descrição"],types.map(t=>[t.id,t.name,t.days_validity,t.description||"—"]));
  const employeeSearch=$("#employee-search")?.value.trim().toLocaleLowerCase("pt-BR")||"";
  const employeeOptions=employees.filter(e=>!employeeSearch||e.name.toLocaleLowerCase("pt-BR").includes(employeeSearch)||String(e.registration||"").toLocaleLowerCase("pt-BR").includes(employeeSearch));
  const employeeSelect=$("#employee-select");if(employeeSelect){const previous=employeeSelect.value;employeeSelect.innerHTML='<option value="">Selecione um funcionário</option>'+employeeOptions.map(e=>'<option value="'+esc(e.id)+'">'+esc(e.name+(e.registration?" — "+e.registration:""))+'</option>').join("");if(employeeOptions.some(e=>String(e.id)===previous))employeeSelect.value=previous;$("#employee-edit-selected").disabled=!employeeSelect.value||!canOperate();}
  window.__grants=grants;
  table("#grant-list",["Funcionário","Tipo","Evento","Validade","Total","Disponível","Adicionado por","Status","Ações"],grants.map(g=>[g.employee,g.leave_type,g.event_date,g.valid_until,Number(g.total_amount),Number(g.available_amount),g.created_by||"—",g.expired?"Expirada":"Válida",canOperate()?"Gerenciar":"—"]));
  $("#grant-list")?.querySelectorAll("tbody tr").forEach((tr,i)=>{const grant=grants[i];if(!grant)return;const td=tr.lastElementChild;td.textContent="";if(canOperate()){const edit=document.createElement("button");edit.className="secondary";edit.textContent="Editar";edit.addEventListener("click",()=>loadGrant(grant.id));const del=document.createElement("button");del.className="secondary";del.textContent="Excluir";del.style.marginLeft="6px";del.addEventListener("click",async()=>{if(!confirm("Excluir este folga? Folgas com histórico não podem ser excluídos."))return;try{await api("/api/grants/"+grant.id,{method:"DELETE"});await refresh()}catch(e){notify(e.message,true)}});td.append(edit,del)}else td.textContent="—";});
  table("#balances",["Funcionário","Categoria","Tipo","Data do evento","Validade","Saldo"],balances.map(b=>[b.employee,b.category||"—",b.leave_type,b.event_date,b.valid_until,Number(b.balance).toLocaleString("pt-BR",{maximumFractionDigits:2})]));
  renderGeneralHistory(history);
  table("#limit-list",["Categoria","Limite diário"],limits.map(l=>[l.category,l.daily_limit==null?"Sem limite":l.daily_limit]));
  table("#expired-list",["Funcionário","Tipo de folga","Data do evento","Validade","Quantidade original","Saldo restante"],grants.filter(g=>g.expired).map(g=>[g.employee,g.leave_type,g.event_date,g.valid_until,g.total_amount,g.available_amount]));
  const selectedEmployee=Number($("#leave-employee-filter")?.value||0);
  const employeeGrants=selectedEmployee?grants.filter(g=>g.employee_id===selectedEmployee):[];
  if($("#employee-grants-table")) table("#employee-grants-table",["Descrição","Data do evento","Validade","Total","Disponível","Adicionado por","Ação"],employeeGrants.map(g=>[g.description||g.leave_type,g.event_date,g.valid_until,Number(g.total_amount),Number(g.available_amount),g.created_by||"—",canOperate()?"Gerenciar":"—"]));
  if($("#employee-grants-table")) $("#employee-grants-table")?.querySelectorAll("tbody tr").forEach((tr,i)=>{const g=employeeGrants[i];if(!g)return;const td=tr.lastElementChild;td.textContent="";if(canOperate()){const b=document.createElement("button");b.className="secondary";b.textContent="Editar";b.addEventListener("click",()=>loadGrant(g.id));const del=document.createElement("button");del.className="secondary danger-button";del.textContent="Excluir";del.style.marginLeft="6px";del.addEventListener("click",async()=>{if(!confirm("Excluir esta folga e devolver o saldo ao gerenciamento?"))return;try{await api("/api/grants/"+g.id,{method:"DELETE"});await refresh()}catch(e){notify(e.message,true)}});td.append(b,del)}});
  const employeeHistory=selectedEmployee?history.filter(h=>h.employee_id===selectedEmployee):[];
  if($("#employee-requests-table"))renderRequestPage(employeeHistory,selectedEmployee);
  if($("#employee-expired-table"))table("#employee-expired-table",["Descrição","Data do evento","Data de validade","Quantidade"],employeeGrants.filter(g=>g.expired).map(g=>[g.description||g.leave_type,g.event_date,g.valid_until,g.available_amount]));
  if($("#available-table")) renderAvailablePage(balances);
  await refreshDashboard();
  fillSelect("#leave-employee-filter",employees.filter(e=>e.active&&e.name.toLocaleLowerCase("pt-BR").includes($("#leave-employee-search").value.trim().toLocaleLowerCase("pt-BR"))),e=>e.name,"Selecione funcionário");

  fillSelect("#bank-employee",employees.filter(e=>e.active),e=>e.name);
  fillSelect("#grant-type",types.filter(t=>t.active),t=>t.name+" — "+t.days_validity+" dias");
  fillSelect("#use-grant",grants.filter(g=>!g.expired&&Number(g.available_amount)>0),g=>g.employee+" | "+g.leave_type+" | saldo "+g.available_amount+" | vence "+g.valid_until);
  fillDatalist("#cbo-codes",lookups.cbos.map(x=>x.code));
  fillDatalist("#unit-codes",lookups.units.map(x=>x.cnes));
  fillDatalist("#team-codes",lookups.teams.map(x=>x.ine));
  fillDatalist("#council-codes",lookups.councils.map(x=>x.sigla));
  fillDatalist("#state-codes",lookups.states.map(x=>x.uf));
  fillDatalist("#agency-codes",lookups.agencies.map(x=>x.sigla));
  fillDatalist("#municipality-codes",lookups.municipalities.map(x=>x.code));
  fillDatalist("#category-codes",lookups.cbos.map(x=>x.category));
  fillDatalist("#history-category-codes",lookups.cbos.map(x=>x.category).concat(employees.map(x=>x.category)));
  if(window.__role==="admin") {
    const [users,audit,units]=await Promise.all([api("/api/users"),api("/api/audit"),api("/api/admin/units")]);
    const selector=$("#manage-unit"), selected=selector.value;
    selector.replaceChildren(new Option("Selecione uma unidade",""));
    for(const u of units)selector.add(new Option(u.name,u.id));
    selector.value=selected;
    const account=$("#account-unit"), previous=account.value;
    account.replaceChildren(new Option("Selecione uma unidade",""));
    for(const u of units.filter(u=>u.active))account.add(new Option(u.name,u.id));
    account.value=previous;
    const owner=$("#owner-unit-select"), current=owner.value;
    owner.replaceChildren(new Option("Selecione uma unidade",""));
    for(const u of units.filter(u=>u.active))owner.add(new Option(u.name,u.id));
    owner.value=current;
    if(current){const u=units.find(u=>String(u.id)===current);if(u)$("#dashboard-unit-label").textContent=u.name;}
    const renderUnit=()=>{
      const unit=units.find(u=>String(u.id)===selector.value);
      if(!unit){$("#access-unit-list").replaceChildren();return}
      table("#access-unit-list",["Unidade","Situação","Ações"],[[unit.name,unit.active?"Ativa":"Inativa",""]]);
      const td=$("#access-unit-list").querySelector("tbody tr").lastElementChild;
      const edit=document.createElement("button");edit.type="button";edit.className="secondary";edit.textContent="Editar";
      edit.onclick=async()=>{const name=prompt("Novo nome da unidade",unit.name);if(!name)return;try{await api("/api/admin/units/"+unit.id,{method:"PUT",body:JSON.stringify({name})});await refresh();notify("Unidade atualizada com sucesso.")}catch(e){notify(e.message,true)}};
      const button=document.createElement("button");button.type="button";button.className="secondary danger-button";button.textContent="Excluir";
      button.onclick=async()=>{const confirmation=prompt("ATENÇÃO: todos os funcionários, usuários e registros desta unidade serão excluídos definitivamente. Digite o nome exato da unidade: "+unit.name);if(confirmation!==unit.name)return;try{await api("/api/admin/units/"+unit.id+"?confirmation="+encodeURIComponent(confirmation),{method:"DELETE"});if(current===String(unit.id)){const next=units.find(u=>u.id!==unit.id&&u.active);if(next)owner.value=String(next.id)}selector.value="";await refresh();notify("Unidade excluída com sucesso.")}catch(e){notify(e.message,true)}};
      td.append(edit,button);
    };
    selector.onchange=renderUnit;renderUnit();
    const unitNames=new Map(units.map(u=>[u.id,u.name]));
    const userSelector=$("#manage-user"), previousUser=userSelector.value;
    userSelector.replaceChildren(new Option("Selecione um usuário",""));
    for(const u of users)userSelector.add(new Option(u.username+" — "+(unitNames.get(u.access_unit_id)||"Administrador"),u.id));
    userSelector.value=previousUser;
    const renderUser=()=>{
    const visibleUsers=users.filter(u=>String(u.id)===userSelector.value);
    if(!visibleUsers.length){$("#user-list").replaceChildren();return;}
    table("#user-list",["ID","CPF / Usuário","Perfil","Unidade","Ativo","Criado em","Ações"],visibleUsers.map(u=>[u.id,u.username,u.role,u.role==="admin"?"Todas as unidades":(unitNames.get(u.access_unit_id)||"Sem unidade"),u.active?"Sim":"Não",u.created_at,"Gerenciar"]));
    $("#user-list")?.querySelectorAll("tbody tr").forEach((tr,i)=>{
      const user=visibleUsers[i]; if(!user)return;const td=tr.lastElementChild;td.textContent="";
      const toggle=document.createElement("button");toggle.className="secondary";toggle.textContent=user.active?"Desativar":"Ativar";
      toggle.disabled=user.username===window.__username;
      toggle.addEventListener("click",async()=>{if(!confirm((user.active?"Desativar":"Ativar")+" usuário "+user.username+"?"))return;try{await api("/api/users/"+user.id,{method:"PATCH",body:JSON.stringify({active:!user.active})});await refresh()}catch(e){notify(e.message,true)}});
      const reset=document.createElement("button");reset.className="secondary";reset.textContent="Nova senha";reset.style.marginLeft="6px";
      reset.addEventListener("click",async()=>{const password=prompt("Digite a nova senha (mínimo 12 caracteres):");if(password===null)return;if(password.length<12){notify("A senha precisa ter pelo menos 12 caracteres.");return}try{await api("/api/users/"+user.id,{method:"PATCH",body:JSON.stringify({password})});notify("Senha redefinida.")}catch(e){notify(e.message,true)}});
      const delUser=document.createElement("button");delUser.className="secondary danger-button";delUser.textContent="Excluir";delUser.style.marginLeft="6px";delUser.disabled=user.username===window.__username;delUser.addEventListener("click",async()=>{if(!confirm("Excluir definitivamente o usuário "+user.username+"?"))return;try{await api("/api/users/"+user.id,{method:"DELETE"});await refresh()}catch(e){notify(e.message,true)}});td.append(toggle,reset,delUser);
    });
    };userSelector.onchange=renderUser;renderUser();
    table("#audit-list",["Data","Usuário","Ação","Entidade","ID","Detalhe"],audit.map(a=>[a.created_at,a.username,a.action,a.entity,a.entity_id??"—",a.detail||"—"]));
  }
  $("#status").textContent=window.__username;
 } catch(e) { $("#status").textContent="Falha ao carregar: "+(e.message||"verifique o servidor"); console.error("Falha ao atualizar MARKYS:",e); }
}
async function loadEmployee(id) {
 try {
  const values=await api("/api/employees/"+id);setForm($("#employee-form"),values);$("#employee-id").value=id;
  $("#employee-save").textContent="Salvar alterações";$("#employee-cancel-edit")?.classList.remove("hidden");$("#employee-form").scrollIntoView({behavior:"smooth",block:"start"});
 } catch(e){notify(e.message,true)}
}
async function loadGrant(id) {
 const grant=(window.__grants||[]).find(g=>g.id===id);if(!grant)return;
 $("#leave-employee-search").value="";const picker=$("#leave-employee-filter");fillSelect("#leave-employee-filter",(window.__employees||[]).filter(e=>e.active||e.id===grant.employee_id),e=>e.name,"Selecione funcionário");if(!Array.from(picker.options).some(o=>o.value===String(grant.employee_id)))picker.add(new Option(grant.employee,String(grant.employee_id)));picker.value=String(grant.employee_id);
 document.querySelector('[data-panel="leave-center"]').click();document.querySelector('[data-leave-view="manage"]').click();$("#grant-form").classList.remove("hidden");
 setForm($("#grant-form"),{id:grant.id,employee_id:grant.employee_id,leave_type_id:grant.leave_type_id,
   event_date:grant.event_date,quantity:grant.total_amount,description:grant.description||""});
 $("#grant-id").value=grant.id;$("#grant-employee-id").value=grant.employee_id;$("#grant-employee-name").value=grant.employee;$("#grant-employee-label").classList.remove("hidden");$("#grant-save").textContent="Salvar folga";$("#grant-cancel-edit").classList.remove("hidden");
 $("#grant-form").scrollIntoView({behavior:"smooth",block:"start"});
}
function clearGrantForm(){ $("#grant-form").reset();$("#grant-id").value="";$("#grant-employee-id").value="";$("#grant-employee-label").classList.add("hidden");$("#grant-save").textContent="Adicionar";$("#grant-cancel-edit").classList.add("hidden");}
function submit(form,path,map,done=refresh) {
 $(form).addEventListener("submit",async ev=>{ev.preventDefault();const formElement=ev.currentTarget;const raw=Object.fromEntries(new FormData(formElement).entries());try{await api(path,{method:"POST",body:JSON.stringify(map(raw))});formElement.reset();await done();notify("Cadastro feito com sucesso.")}catch(e){notify(e.message,true)}});
}
$("#employee-cancel-edit")?.addEventListener("click",clearEmployeeForm);
$("#employee-search")?.addEventListener("input",()=>{const q=$("#employee-search").value.trim().toLocaleLowerCase("pt-BR");const list=(window.__employees||[]).filter(e=>!q||e.name.toLocaleLowerCase("pt-BR").includes(q)||String(e.registration||"").toLocaleLowerCase("pt-BR").includes(q));const select=$("#employee-select");if(select){const current=select.value;select.innerHTML='<option value="">Selecione um funcionário</option>'+list.map(e=>'<option value="'+esc(e.id)+'">'+esc(e.name+(e.registration?" — "+e.registration:""))+'</option>').join("");if(list.some(e=>String(e.id)===current))select.value=current;$("#employee-edit-selected").disabled=!select.value||!canOperate();}});
$("#employee-select")?.addEventListener("change",()=>{$("#employee-edit-selected").disabled=!$("#employee-select").value||!canOperate();});
$("#employee-edit-selected")?.addEventListener("click",()=>{const id=Number($("#employee-select").value);if(id)loadEmployee(id);});
$("#employee-form").addEventListener("submit",async ev=>{
 ev.preventDefault();if(!canOperate())return;
 const raw=Object.fromEntries(new FormData(ev.currentTarget).entries());const id=raw.id;delete raw.id;
 const data={...raw};
 for(const k of ["contract_id","sector_id"])data[k]=data[k]?Number(data[k]):null;
 for(const k of Object.keys(data))if(data[k]==="")data[k]=null;
 data.name=raw.name;
 try{await api(id?"/api/employees/"+id:"/api/employees",{method:id?"PUT":"POST",body:JSON.stringify(data)});clearEmployeeForm();await refresh();notify("Funcionário salvo com sucesso.")}catch(e){notify(e.message,true)}
});


submit("#type-form","/api/leave-types",v=>({name:v.name,description:v.description||null,days_validity:Number(v.days_validity)}));
$("#grant-form").addEventListener("submit",async ev=>{
 ev.preventDefault();if(!canOperate())return;
 const raw=Object.fromEntries(new FormData(ev.currentTarget).entries());const id=raw.id;delete raw.id;
 const payload={...raw,employee_id:Number(id?raw.employee_id:$("#leave-employee-filter").value),leave_type_id:Number(raw.leave_type_id),quantity:Number(raw.quantity),description:raw.description||null};
 if(!Number.isInteger(payload.employee_id)||payload.employee_id<=0){notify("Selecione um funcionário.",true);return;}try{await api(id?"/api/grants/"+id:"/api/grants",{method:id?"PUT":"POST",body:JSON.stringify(payload)});clearGrantForm();await refresh();notify("Folga salva com sucesso.")}catch(e){notify(e.message,true)}
});
$("#grant-cancel-edit").addEventListener("click",()=>{$("#grant-form").classList.add("hidden");clearGrantForm()});
$("#leave-employee-filter").addEventListener("change",()=>refresh());
$("#leave-employee-search").addEventListener("input",ev=>{const q=ev.currentTarget.value.trim().toLocaleLowerCase("pt-BR");const items=(window.__employees||[]).filter(e=>e.active&&e.name.toLocaleLowerCase("pt-BR").includes(q));fillSelect("#leave-employee-filter",items,e=>e.name,"Selecione funcionário");if(items.length===1){$("#leave-employee-filter").value=String(items[0].id);refresh().catch(e=>notify(e.message,true));}});
$("#leave-employee-search").addEventListener("focus",()=>{const q=$("#leave-employee-search").value.trim().toLocaleLowerCase("pt-BR");const items=(window.__employees||[]).filter(e=>e.active&&e.name.toLocaleLowerCase("pt-BR").includes(q));fillSelect("#leave-employee-filter",items,e=>e.name,"Selecione funcionário");});
document.querySelectorAll(".leave-view").forEach(b=>b.addEventListener("click",()=>{document.querySelectorAll(".leave-view").forEach(x=>x.classList.toggle("active",x===b));document.querySelectorAll(".leave-view-panel").forEach(x=>x.classList.toggle("active",x.id==="leave-view-"+b.dataset.leaveView));}));
$("#new-grant-open").addEventListener("click",()=>{if(!$("#leave-employee-filter").value){notify("Selecione um funcionário primeiro.");return;}clearGrantForm();$("#grant-form").classList.remove("hidden");$("#grant-form").scrollIntoView({behavior:"smooth",block:"nearest"});});
$("#grant-cancel-edit").addEventListener("click",()=>{$("#grant-form").classList.add("hidden");clearGrantForm()});
$("#new-request-open").addEventListener("click",()=>{const sel=$("#request-grant");sel.innerHTML='<option value="">Selecione uma folga disponível</option>'+((window.__grants||[]).filter(g=>g.employee_id===Number($("#leave-employee-filter").value)&&!g.expired&&Number(g.available_amount)>0).map(g=>'<option value="'+g.id+'">'+esc(g.description||g.leave_type)+' — saldo '+g.available_amount+'</option>').join(""));$("#request-date").value=new Date().toISOString().slice(0,10);$("#request-form").classList.remove("hidden");$("#request-month").value=$("#request-date").value.slice(0,7);selectedRequestDays.clear();drawRequestDays()});
$("#request-cancel").addEventListener("click",()=>{$("#request-form").reset();$("#request-form").classList.add("hidden")});
$("#request-grant").addEventListener("change",()=>{const g=(window.__grants||[]).find(x=>x.id===Number($("#request-grant").value));$("#request-event-date").value=g?.event_date||"";$("#request-valid-until").value=g?.valid_until||"";});
$("#request-form").addEventListener("submit",async ev=>{ev.preventDefault();if(!canOperate())return;const v=Object.fromEntries(new FormData(ev.currentTarget).entries());try{if(!selectedRequestDays.size)throw new Error("Selecione ao menos uma data.");await api("/api/history/batch",{method:"POST",body:JSON.stringify({grant_id:Number(v.grant_id),leave_dates:[...selectedRequestDays],requested_at:v.requested_at,quantity:Number(v.quantity),shift:v.shift})});selectedRequestDays.clear();$("#request-form").reset();$("#request-form").classList.add("hidden");await refresh();notify("Solicitação registrada com sucesso.")}catch(e){notify(e.message,true)}});


$("#history-filter").addEventListener("submit",ev=>{ev.preventDefault();refresh()});
$("#history-clear").addEventListener("click",()=>{$("#history-filter").reset();refresh()});
submit("#use-form","/api/history",v=>({...v,grant_id:Number(v.grant_id),quantity:Number(v.quantity)}));
submit("#limit-form","/api/limits",v=>({...v,daily_limit:v.daily_limit===""?null:Number(v.daily_limit)}));
submit("#user-form","/api/admin/accounts",v=>({cpf:v.cpf,password:v.password,unit_id:Number(v.unit_id)}),async()=>{await refresh()});
submit("#access-unit-form","/api/admin/units",v=>({name:v.name}),refresh);
$("#owner-unit-select").addEventListener("change",async ev=>{
  const id=Number(ev.target.value); if(!id)return;
  ++dashboardVersion;try{await api("/api/admin/select-unit",{method:"POST",body:JSON.stringify({unit_id:id})});document.querySelectorAll("#app-content form").forEach(f=>f.reset());document.querySelectorAll("#app-content input[type=hidden]").forEach(e=>e.value="");for(const panel of ["exp-vac","exp-lic","exp-rep","exp-cal"]){document.querySelectorAll("#"+panel+" .table-wrap").forEach(e=>e.replaceChildren())}await boot();notify("Unidade alterada com sucesso.")}catch(e){notify(e.message,true)}
});
const rememberedLogin=localStorage.getItem("markys_remembered_login")||"";
$("#login-cpf").value=rememberedLogin;
$("#remember-login").checked=Boolean(rememberedLogin);
$("#unit-setup-form").addEventListener("submit",async ev=>{
  ev.preventDefault();
  const form=ev.currentTarget;
  const name=String(new FormData(form).get("name")||"").trim();
  try {
    await api("/api/unit",{method:"POST",body:JSON.stringify({name})});
    await boot();
  } catch(e) { $("#unit-setup-error").textContent=e.message; }
});
$("#login-form").addEventListener("submit",async ev=>{ev.preventDefault();const formElement=ev.currentTarget;$("#login-error").className="error";$("#login-error").style.color="";const v=Object.fromEntries(new FormData(formElement).entries());v.username=$("#login-cpf").value.trim();try{await api("/api/auth/login",{method:"POST",body:JSON.stringify(v)});if($("#remember-login").checked)localStorage.setItem("markys_remembered_login",v.username);else localStorage.removeItem("markys_remembered_login");formElement.reset();await boot()}catch(e){$("#login-error").textContent=e.message}});
$("#forgot-password-link").addEventListener("click",ev=>{ev.preventDefault();$("#forgot-password-help").classList.toggle("hidden");});
$("#register-link").addEventListener("click",ev=>{ev.preventDefault();$("#registration-area").classList.toggle("hidden");if(!$("#registration-area").classList.contains("hidden"))$("#registration-area").scrollIntoView({behavior:"smooth",block:"nearest"});});
$("#registration-form").addEventListener("submit",async ev=>{ev.preventDefault();const v=Object.fromEntries(new FormData(ev.currentTarget).entries());const cpf=v.cpf.replace(/\D/g,"");if(v.password!==v.confirm_password){$("#registration-error").textContent="As senhas não conferem.";return;}try{await api("/api/auth/register",{method:"POST",body:JSON.stringify({cpf,password:v.password,confirm_password:v.confirm_password})});$("#login-cpf").value=cpf;$("#registration-form").reset();$("#registration-area").classList.add("hidden");$("#login-error").textContent="Cadastro realizado. Entre com seu CPF e senha.";$("#login-error").classList.remove("error");$("#login-error").style.color="#176b42";}catch(e){$("#registration-error").textContent=e.message;}});
$("#admin-password-form").addEventListener("submit",async ev=>{ev.preventDefault();const formElement=ev.currentTarget;const v=Object.fromEntries(new FormData(formElement).entries());if(v.new_password!==v.confirm_password){$("#password-change-message").textContent="A confirmação da nova senha não confere." ;$("#password-change-message").classList.remove("hidden");return;}try{await api("/api/auth/change-password",{method:"POST",body:JSON.stringify({current_password:v.current_password,new_password:v.new_password,confirm_password:v.confirm_password})});formElement.reset();$("#password-change-message").textContent="Senha administrativa alterada com sucesso." ;$("#password-change-message").classList.remove("hidden");}catch(e){$("#password-change-message").textContent=e.message;$("#password-change-message").classList.remove("hidden");}});
$("#logout").addEventListener("click",async()=>{try{await api("/api/auth/logout",{method:"POST"});}finally{++dashboardVersion;window.__username=null;window.__role=null;document.body.classList.remove("play-only");$("#login-form").reset();$("#login-error").textContent="";$("#app-content").classList.add("hidden");$("#login-panel").classList.remove("hidden");$("#logout").classList.add("hidden");$("#status").textContent="Acesso restrito";document.querySelectorAll(".panel,.tab").forEach(x=>x.classList.remove("active"));$("#login-panel").classList.add("active");$("#login-cpf").focus();}});
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>{if(window.__role==="play"&&b.dataset.panel!=="play")return;if(b.dataset.panel==="users" && window.__role!=="admin")return;if(!$("#"+b.dataset.panel))return;document.querySelectorAll(".tab,.panel").forEach(x=>x.classList.remove("active"));b.classList.add("active");$("#"+b.dataset.panel).classList.add("active");if(b.dataset.panel==="dashboard")refreshDashboard();if(b.dataset.panel==="leave-center"){if($("#leave-employee-filter"))$("#leave-employee-filter").value="";if($("#leave-employee-search"))$("#leave-employee-search").value="";document.querySelector('[data-leave-view="manage"]').click();refresh();}}));
$("#refresh")?.addEventListener("click",refresh);
$("#expired-refresh").addEventListener("click",refresh);

api("/api/auth/status").then(s=>{window.__username=s.username;window.__role=s.role;return boot()}).catch(e=>{$("#status").textContent="Servidor indisponível";console.error("MARKYS não conseguiu conectar:",e)});


// Padroniza campos de texto em maiúsculas sem alterar senhas nem o valor técnico de campos ocultos.
document.addEventListener("input",ev=>{const el=ev.target;if(!(el instanceof HTMLInputElement||el instanceof HTMLTextAreaElement))return;if(["password","hidden","file","date","number","email"].includes(el.type)||el.readOnly||el.disabled)return;const start=el.selectionStart,end=el.selectionEnd;const upper=el.value.toLocaleUpperCase("pt-BR");if(el.value!==upper){el.value=upper;try{el.setSelectionRange(start,end)}catch(_){}}});


/* Importação local e navegação */
const iconPaths={home:'<path d="M3 10 12 3l9 7v10H3z"/><path d="M9 20v-7h6v7"/>',users:'<circle cx="9" cy="7" r="3"/><path d="M2 20v-3a7 7 0 0 1 14 0v3M17 4a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v2"/>',calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4"/>',gift:'<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v9h14v-9M12 8v13M12 8C3 8 5 0 9 4l3 4c9 0 7-8 3-4z"/>'};
const originalIcons={home:"INICIO.png",documents:"DOCUMENTOS.png",users:"FUNCIONARIOS.png",leaves:"FOLGAS.png",vacations:"FÉRIAS.png",licenses:"LICENÇAS.png",reports:"RELATÓRIOS.png",calendar:"CALENDÁRIO.png",lock:"ACESSOS.png",gift:"ANIVERSARIANTES.png",check:"CERTO.png"};
document.querySelectorAll("[data-icon]").forEach(el=>{const file=originalIcons[el.dataset.icon];if(file){const img=document.createElement("img");img.src="/static/"+encodeURIComponent(file);img.alt="";el.replaceChildren(img);}});
$("#sidebar-toggle")?.addEventListener("click",()=>{const collapsed=document.body.classList.toggle("sidebar-collapsed");$("#sidebar-toggle").setAttribute("aria-expanded",String(!collapsed));$("#sidebar-toggle").setAttribute("aria-label",collapsed?"Expandir menu":"Recolher menu");});

// Paginação local dos saldos, sem novas consultas ao servidor.
function renderAvailablePage(balances){
  const host=$("#available-table");if(!host)return;
  const unit=$("#owner-unit-select")?.value||"";
  if(host.dataset.unit!==unit){host.dataset.unit=unit;host.dataset.page="1";}
  const size=10,total=balances.length,pages=Math.max(1,Math.ceil(total/size));
  let page=Math.max(1,Math.min(pages,Number(host.dataset.page)||1));
  host.dataset.page=String(page);
  const start=(page-1)*size;
  table("#available-table",["Nome","Categoria","Quantidade de folgas"],balances.slice(start,start+size).map(b=>[b.employee,b.leave_type,Number(b.balance).toLocaleString("pt-BR")]));
  const nav=$("#available-pagination");if(!nav)return;
  nav.replaceChildren();nav.hidden=total===0;
  const make=(label,target,disabled)=>{const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.disabled=disabled;b.onclick=()=>{host.dataset.page=String(target);renderAvailablePage(balances)};return b};
  const info=document.createElement("span");info.setAttribute("aria-live","polite");info.textContent=total?("Exibindo "+(start+1)+"–"+Math.min(start+size,total)+" de "+total+" | Página "+page+" de "+pages):"Nenhum registro";
  nav.append(make("Anterior",page-1,page===1),info,make("Próxima",page+1,page===pages));
}

const selectedRequestDays=new Set();
function drawRequestDays(){
 const month=$("#request-month").value,host=$("#request-days");host.replaceChildren();if(!month)return;
 const [y,m]=month.split("-").map(Number),count=new Date(y,m,0).getDate();
 for(let i=0;i<new Date(y,m-1,1).getDay();i++)host.append(document.createElement("span"));
 for(let d=1;d<=count;d++){const value=month+"-"+String(d).padStart(2,"0"),b=document.createElement("button");b.type="button";b.className=selectedRequestDays.has(value)?"":"secondary";b.style.padding="5px";b.textContent=d;b.setAttribute("aria-pressed",String(selectedRequestDays.has(value)));b.onclick=()=>{if(selectedRequestDays.has(value))selectedRequestDays.delete(value);else selectedRequestDays.add(value);drawRequestDays()};host.append(b)}
 $("#request-days-count").textContent=selectedRequestDays.size+" dia(s) · "+(selectedRequestDays.size*Number($("#request-quantity").value)).toLocaleString("pt-BR")+" folga(s)";
}
$("#request-month").onchange=()=>{selectedRequestDays.clear();drawRequestDays()};
$("#request-quantity").onchange=()=>{const half=$("#request-quantity").value==="0.5";$("#request-shift").value=half?"MANHÃ":"INTEGRAL";drawRequestDays()};
function renderRequestPage(list,employee){
 const host=$("#employee-requests-table"),nav=$("#request-pagination"),key=($("#owner-unit-select")?.value||"")+":"+employee;
 if(host.dataset.key!==key){host.dataset.key=key;host.dataset.page="1"}
 const pages=Math.max(1,Math.ceil(list.length/5)),page=Math.min(pages,Math.max(1,Number(host.dataset.page)||1)),start=(page-1)*5;host.dataset.page=page;
 table("#employee-requests-table",["Data da solicitação","Descrição","Data do evento","Data do usufruto","Adicionado por"],list.slice(start,start+5).map(h=>[h.requested_at,h.leave_type,h.event_date||"—",h.leave_date,h.created_by]));
 nav.replaceChildren();if(!list.length)return;
 nav.style.cssText="display:flex;justify-content:center;align-items:center;gap:12px;margin:14px 0;flex-wrap:wrap";
 const btn=(label,target,disabled)=>{const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.disabled=disabled;b.onclick=()=>{if(host.dataset.key!==key)return;host.dataset.page=target;renderRequestPage(list,employee)};return b};
 const info=document.createElement("span");info.textContent="Página "+page+" de "+pages+" | "+list.length+" registros";nav.append(btn("Anterior",page-1,page===1),info,btn("Próxima",page+1,page===pages));
}

function renderGeneralHistory(history){
 const host=$("#history-list"),nav=$("#history-pagination");
 const employee=$("#leave-employee-filter").value;
 const key=($("#owner-unit-select")?.value||"")+":"+employee+":"+new URLSearchParams(new FormData($("#history-filter"))).toString();
 if(host.dataset.key!==key){host.dataset.key=key;host.dataset.page="1"}
 const list=employee?history.filter(h=>String(h.employee_id)===employee):history;
 const pages=Math.max(1,Math.ceil(list.length/10)),page=Math.min(pages,Math.max(1,Number(host.dataset.page)||1));host.dataset.page=page;
 const visible=list.slice((page-1)*10,page*10);
  table("#history-list",["Data de gozo","Funcionário","Categoria","Tipo","Quantidade","Turno","Registrado por","Ação"],visible.map(h=>[h.leave_date,h.employee,h.category||"—",h.leave_type,h.quantity,h.shift,h.created_by,canOperate()?"Cancelar":"—"]));
  $("#history-list")?.querySelectorAll("tbody tr").forEach((tr,i)=>{const item=visible[i];if(!item)return;const td=tr.lastElementChild;td.textContent="";if(canOperate()){const b=document.createElement("button");b.className="secondary";b.textContent="Cancelar";b.addEventListener("click",async()=>{if(confirm("Cancelar este gozo e devolver a quantidade ao saldo?")){try{await api("/api/history/"+item.id,{method:"DELETE"});await refresh()}catch(e){notify(e.message,true)}}});td.appendChild(b)}else td.textContent="—";});

 nav.replaceChildren();if(!list.length)return;
 const button=(label,target,disabled)=>{const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.disabled=disabled;b.onclick=()=>{if(host.dataset.key!==key)return;host.dataset.page=target;renderGeneralHistory(history)};return b};
 const info=document.createElement("span");info.textContent="Página "+page+" de "+pages+" | "+list.length+" registros";nav.append(button("Anterior",page-1,page===1),info,button("Próxima",page+1,page===pages));
}

async function refreshSecurity(){
 try{
  const [sessions,events]=await Promise.all([api("/api/admin/security/sessions"),api("/api/admin/security/events")]);
  if(window.__role!=="admin")return;
  const stamp=n=>new Date(n*1000).toLocaleString("pt-BR",{timeZone:"America/Manaus"});
  table("#security-sessions",["Usuário","Login","Última atividade","Ação"],sessions.map(s=>[s.username,stamp(s.started_at),stamp(s.last_seen),s.current?"Sessão atual":"Encerrar"]));
  $("#security-sessions").querySelectorAll("tbody tr").forEach((tr,i)=>{
   const s=sessions[i];if(!s||s.current)return;
   const td=tr.lastElementChild;td.textContent="";
   const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent="Encerrar";
   b.onclick=async()=>{if(!confirm("Encerrar esta sessão?"))return;try{await api("/api/admin/security/sessions/"+encodeURIComponent(s.id),{method:"DELETE"});await refreshSecurity();notify("Sessão encerrada.")}catch(e){notify(e.message,true)}};
   td.appendChild(b);
  });
  const labels={LOGIN:"Login realizado",LOGIN_FAILED:"Tentativa inválida",LOGIN_BLOCKED:"Login bloqueado",REVOKE_SESSION:"Sessão encerrada",CHANGE_PASSWORD:"Senha alterada"};
  table("#security-events",["Data e hora","Usuário","Evento","Detalhes"],events.map(e=>[e.created_at?new Date(e.created_at).toLocaleString("pt-BR",{timeZone:"America/Manaus"}):"—",e.username,labels[e.action]||e.action,e.detail||"—"]));
 }catch(e){notify(e.message,true)}
}
$("#security-refresh")?.addEventListener("click",refreshSecurity);
