(()=>{
const form=document.getElementById("document-form"), search=document.getElementById("document-search"), host=document.getElementById("document-list"), nav=document.getElementById("document-pagination");
let items=[],groups=[],pages={},opened=new Set();
const groupForm=document.getElementById("document-group-form");
const kind=d=>d.mime==="application/pdf"?"PDF":/\.xlsx?$/i.test(d.filename)?"EXCEL":"WORD";
function button(label,action){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.onclick=action;return b}
function render(){
 const term=search.value.trim().toLocaleLowerCase("pt-BR");
 host.replaceChildren();nav.replaceChildren();
 for(const group of groups){
  const list=items.filter(d=>d.category===group&&[d.title,d.filename,group].some(v=>v.toLocaleLowerCase("pt-BR").includes(term)));
  if(term&&!list.length)continue;
  const section=document.createElement("details"),summary=document.createElement("summary");summary.textContent=group+" ("+list.length+")";section.append(summary);section.open=!!term||opened.has(group);section.ontoggle=()=>{if(section.open)opened.add(group);else opened.delete(group)};
  for(const type of ["PDF","EXCEL","WORD"]){
   const key=group+"|"+type,all=list.filter(d=>kind(d)===type),sub=document.createElement("details"),heading=document.createElement("summary");
   heading.textContent=type+" ("+all.length+")";sub.append(heading);sub.open=!!term||opened.has(key);sub.ontoggle=()=>{if(sub.open)opened.add(key);else opened.delete(key)};
   const total=Math.max(1,Math.ceil(all.length/10)),page=Math.min(pages[key]||1,total);
   for(const d of all.slice((page-1)*10,page*10)){
    const row=document.createElement("div");row.className="form-actions";const name=document.createElement("span");name.textContent=d.title;row.append(name);
    const a=document.createElement("a");a.href="/api/documents/"+d.id+"/file";a.target="_blank";a.rel="noopener noreferrer";a.textContent=type==="PDF"?"Abrir / imprimir":"Baixar / imprimir";row.append(a);
    if(window.__role==="admin"){
     row.append(button("Editar descrição",async()=>{const title=prompt("Descrição do documento",d.title);if(!title||!title.trim())return;try{await api("/api/documents/"+d.id,{method:"PATCH",body:JSON.stringify({title})});await load();notify("Descrição atualizada.")}catch(e){notify(e.message,true)}}));
     row.append(button("Excluir",async()=>{if(!confirm("Excluir de todas as unidades?"))return;try{await api("/api/documents/"+d.id,{method:"DELETE"});await load();notify("Documento excluído.")}catch(e){notify(e.message,true)}}));
    }sub.append(row);
   }
   if(!all.length){const empty=document.createElement("p");empty.textContent="Nenhum documento.";sub.append(empty)}
   if(total>1){const bar=document.createElement("div");bar.className="form-actions";const prev=button("Anterior",()=>{pages[key]=page-1;render()}),next=button("Próxima",()=>{pages[key]=page+1;render()});prev.disabled=page===1;next.disabled=page===total;bar.append(prev,"Página "+page+" de "+total,next);sub.append(bar)}
   section.append(sub);
  }host.append(section);
 }
}
async function load(){try{[items,groups]=await Promise.all([api("/api/documents"),api("/api/documents/groups")]);const select=form.elements.category,old=select.value;select.replaceChildren(new Option("Selecione",""));for(const g of groups)select.add(new Option(g,g));select.value=groups.includes(old)?old:"";render()}catch(e){items=[];groups=[];host.replaceChildren();notify(e.message,true)}}
groupForm.addEventListener("submit",async e=>{e.preventDefault();try{await api("/api/documents/groups",{method:"POST",body:JSON.stringify({name:groupForm.elements.name.value})});groupForm.reset();await load();notify("Classificação criada.")}catch(err){notify(err.message,true)}});
search.addEventListener("input",()=>{pages={};render()});
document.querySelector('[data-panel="documents"]').addEventListener("click",load);
form.addEventListener("submit",async e=>{e.preventDefault();const file=form.elements.file.files[0];if(!file)return;if(file.size>3*1024*1024){notify("Limite temporário de 3 MB por arquivo.",true);return;}const button=form.querySelector("button");button.disabled=true;try{const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file)});await api("/api/documents",{method:"POST",body:JSON.stringify({title:form.elements.title.value,category:form.elements.category.value,filename:file.name,content})});form.reset();await load();notify("Documento incluído.")}catch(err){notify(err.message||"Falha ao incluir documento.",true)}finally{button.disabled=false}});
document.getElementById("logout")?.addEventListener("click",()=>{items=[];groups=[];pages={};opened.clear();host.replaceChildren();nav.replaceChildren();form.reset();groupForm.reset();search.value="";});
})();
