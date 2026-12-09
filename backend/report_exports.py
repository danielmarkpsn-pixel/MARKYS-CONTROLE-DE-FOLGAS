from datetime import date, datetime, timedelta
from io import BytesIO
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer, PageBreak
from .database import get_db
from .database import DATA_DIR
import json
from .expansion_reports import bounds, collect

LABELS = {"ferias":"FÉRIAS","folgas":"FOLGAS","licencas":"LICENÇAS"}

def display(value):
    if value is None: return "—"
    if isinstance(value,(date,datetime)): return value.strftime("%d/%m/%Y")
    return str(value)

def grouped_sections(groups):
    grouped={}
    for item in groups["folgas"]:
        entry=grouped.setdefault(item["employee_id"],[item["funcionario"],[]])
        entry[1].append(display(item["data_inicio"])+(" (½)" if item["quantidade"]==0.5 else ""))
    yield "FOLGAS",("Nome","Datas de usufruto"),[(name,", ".join(dates)) for name,dates in sorted(grouped.values(),key=lambda x:x[0].casefold())],(.40,.60)
    for key in ("ferias","licencas"):
        items=sorted(groups[key],key=lambda x:(x["funcionario"].casefold(),x["data_inicio"]))
        yield LABELS[key],("Nome","Data inicial","Data final"),[(x["funcionario"],x["data_inicio"],x["data_final"] if key=="ferias" else x["retorno_previsto"]-timedelta(days=1)) for x in items],(.60,.20,.20)

def make_list_pdf(groups,unit_name,start,end,title):
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=30,rightMargin=30,topMargin=30,bottomMargin=30)
    styles=getSampleStyleSheet()
    cell=ParagraphStyle("ListCell",fontName="Helvetica",fontSize=10,leading=13)
    head=ParagraphStyle("ListHead",parent=cell,fontName="Helvetica-Bold",textColor=colors.white)
    story=[Paragraph(escape(unit_name),styles["Heading2"]),Paragraph(escape(title),styles["Heading2"]),Paragraph(f"{display(start)} a {display(end)}",styles["Normal"])]
    for label,headers,items,widths in grouped_sections(groups):
        story.extend([Spacer(1,12),Paragraph(label,styles["Heading2"])])
        if not items:
            story.append(Paragraph("Nenhum registro no período.",styles["Normal"]))
            continue
        rows=[[Paragraph(x,head) for x in headers]]
        rows.extend([[Paragraph(escape(display(v)),cell) for v in row] for row in items])
        table=LongTable(rows,colWidths=[doc.width*x for x in widths],repeatRows=1,splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#087F75")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F7F6")]),("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),8)]))
        story.append(table)
    doc.build(story)
    out.seek(0)
    return out

def build_router(current_user,employee_scope):
    router=APIRouter(prefix="/api/expanded-reports")
    @router.get("/export/{format}")
    def export(format:str,request:Request,reference:date,period:str="mensal",user=Depends(current_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        try:
            name = json.loads((DATA_DIR / "unit.json").read_text(encoding="utf-8")).get("name") or "Unidade local"
        except (OSError, ValueError, TypeError):
            name = "Unidade local"
        try: start,end=bounds(reference,period)
        except OverflowError: raise HTTPException(422,"Data inválida.")
        if format != "pdf": raise HTTPException(422,"Formato inválido. Apenas PDF disponível.")
        title={"diario":"BOLETIM DIÁRIO","semanal":"BOLETIM SEMANAL","mensal":"BOLETIM MENSAL","anual":"BOLETIM ANUAL"}[period]
        groups=collect(db,unit,start,end)
        out=make_list_pdf(groups,name,start,end,title)
        from urllib.parse import quote
        fallback=title.replace("Á","A")+".pdf"
        disposition=f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(title+'.pdf',safe='')}"
        return StreamingResponse(out,media_type="application/pdf",headers={"Content-Disposition":disposition,"Cache-Control":"no-store"})
    return router
