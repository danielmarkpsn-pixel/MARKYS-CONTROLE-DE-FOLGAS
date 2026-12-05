(()=>{
const form=document.getElementById("document-form"), search=document.getElementById("document-search"), host=document.getElementById("document-list"), nav=document.getElementById("document-pagination");
let items=[],page=1;
function render(){
 const term=search.value.trim().toLocaleLowerCase("pt-BR");
 const list=items.filter(d=>[d.title,d.category,d.filename].some(v=>v.toLocaleLowerCase("pt-BR").includes(term)));
 const pages=Math.max(1,Math.ceil(list.length/10));page=Math.min(page,pages);
 const visible=list.slice((page-1)*10,page*10);
 table("#document-list",["Documento","Categoria","Formato","Ações"],visible.map(d=>[d.title,d.category,d.filename.split(".").pop().toUpperCase(),""]));
 host.querySelectorAll("tbody tr").forEach((tr,i)=>{
  const d=visible[i],td=tr.lastElementChild,url="/api/documents/"+d.id+"/file";
  const a=document.createElement("a");a.href=url;a.target="_blank";a.rel="noopener noreferrer";a.textContent=d.mime==="application/pdf"?"Abrir / imprimir":"Baixar / imprimir";td.append(a);
  if(window.__role==="admin"){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent="Excluir";b.onclick=async()=>{if(!confirm("Excluir este documento de todas as unidades?"))return;try{await api("/api/documents/"+d.id,{method:"DELETE"});await load();notify("Documento excluído.")}catch(e){notify(e.message,true)}};td.append(" ",b);}
 });
 nav.replaceChildren();
 for(const [label,delta] of [["Anterior",-1],["Próxima",1]]){const b=document.createElement("button");b.type="button";b.className="secondary";b.textContent=label;b.disabled=delta<0?page===1:page===pages;b.onclick=()=>{page+=delta;render()};nav.append(b);}
 const info=document.createElement("span");info.textContent="Página "+page+" de "+pages+" | "+list.length+" documentos";nav.append(info);
}
async function load(){try{items=await api("/api/documents");render()}catch(e){items=[];host.replaceChildren();nav.replaceChildren();notify(e.message,true)}}
search.addEventListener("input",()=>{page=1;render()});
document.querySelector('[data-panel="documents"]').addEventListener("click",load);
form.addEventListener("submit",async e=>{e.preventDefault();const file=form.elements.file.files[0];if(!file)return;if(file.size>10*1024*1024){notify("Limite de 10 MB.",true);return;}const button=form.querySelector("button");button.disabled=true;try{const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(",")[1]);reader.onerror=reject;reader.readAsDataURL(file)});await api("/api/documents",{method:"POST",body:JSON.stringify({title:form.elements.title.value,category:form.elements.category.value,filename:file.name,content})});form.reset();await load();notify("Documento incluído.")}catch(err){notify(err.message||"Falha ao incluir documento.",true)}finally{button.disabled=false}});
document.getElementById("logout")?.addEventListener("click",()=>{items=[];host.replaceChildren();nav.replaceChildren();form.reset();search.value="";});
})();
