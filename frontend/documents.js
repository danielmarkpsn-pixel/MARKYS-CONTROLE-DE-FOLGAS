(() => {
const form=document.getElementById("document-form"), groupForm=document.getElementById("document-group-form"), search=document.getElementById("document-search"), host=document.getElementById("document-list");
let docs=[],groups=[];
const btn=(label,fn)=>{const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.onclick=fn;return b};
function render(){
 const term=search.value.toLocaleLowerCase("pt-BR").trim();
 const rows=docs.filter(d=>[d.title,d.category,d.kind,d.description||""].some(v=>v.toLocaleLowerCase("pt-BR").includes(term)));
 host.replaceChildren();if(!rows.length){host.textContent="Nenhuma referência cadastrada.";return}
 const t=document.createElement("table"),head=t.createTHead().insertRow();
 for(const s of ["Classificação","Documento","Tipo","Observações",...(window.__role==="admin"?["Ações"]:[])]){const th=document.createElement("th");th.textContent=s;head.append(th)}
 const body=t.createTBody();
 for(const d of rows){const tr=body.insertRow();for(const v of [d.category,d.title,d.kind,d.description||"—"])tr.insertCell().textContent=v;
  if(window.__role==="admin"){const td=tr.insertCell();td.append(btn("Editar",async()=>{const title=prompt("Título",d.title);if(!title?.trim())return;try{await api("/api/documents/"+d.id,{method:"PATCH",body:JSON.stringify({title})});await load();notify("Atualizado.")}catch(e){notify(e.message,true)}}),btn("Excluir",async()=>{if(!confirm("Excluir a referência?"))return;try{await api("/api/documents/"+d.id,{method:"DELETE"});await load();notify("Excluído.")}catch(e){notify(e.message,true)}}))}
 }host.append(t);
}
async function load(){try{[docs,groups]=await Promise.all([api("/api/documents"),api("/api/documents/groups")]);const select=form.elements.category,previous=select.value;select.replaceChildren(new Option("Selecione",""));for(const g of groups)select.add(new Option(g,g));select.value=groups.includes(previous)?previous:"";render()}catch(e){notify(e.message,true)}}
groupForm.addEventListener("submit",async e=>{e.preventDefault();try{await api("/api/documents/groups",{method:"POST",body:JSON.stringify({name:groupForm.elements.name.value})});groupForm.reset();await load();notify("Classificação criada.")}catch(error){notify(error.message,true)}});
form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/api/documents",{method:"POST",body:JSON.stringify(Object.fromEntries(new FormData(form)))});form.reset();await load();notify("Referência incluída.")}catch(error){notify(error.message,true)}});
search.addEventListener("input",render);
document.querySelector('[data-panel="documents"]').addEventListener("click",load);
document.getElementById("logout")?.addEventListener("click",()=>{docs=[];groups=[];host.replaceChildren()});
})();