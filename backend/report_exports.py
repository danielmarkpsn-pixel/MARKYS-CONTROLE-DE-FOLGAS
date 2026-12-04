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
from .models import AccessUnit
from .expansion_reports import bounds, collect

LABELS = {"ferias":"FÉRIAS","folgas":"FOLGAS","licencas":"LICENÇAS"}

def display(value):
    if value is None: return "—"
    if isinstance(value,(date,datetime)): return value.strftime("%d/%m/%Y")
    return str(value)

def unified_rows(groups):
    rows=[]
    for key,items in groups.items():
        for item in items:
            start=item["data_inicio"]
            end=item["data_final"] if key=="ferias" else item["retorno_previsto"]-timedelta(days=1) if key=="licencas" else start
            rows.append((item["funcionario"],LABELS[key],start,end))
    return sorted(rows,key=lambda r:(r[0].casefold(),r[2],r[1]))

def make_list_pdf(groups,unit_name,start,end,title):
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=30,rightMargin=30,topMargin=30,bottomMargin=30)
    styles=getSampleStyleSheet()
    cell=ParagraphStyle("ListCell",fontName="Helvetica",fontSize=10,leading=13)
    head=ParagraphStyle("ListHead",parent=cell,fontName="Helvetica-Bold",textColor=colors.white)
    rows=[[Paragraph(x,head) for x in ("Nome","Tipo","Data inicial","Data final")]]
    rows.extend([[Paragraph(escape(display(v)),cell) for v in row] for row in unified_rows(groups)])
    table=LongTable(rows,colWidths=[doc.width*x for x in (.46,.20,.17,.17)],repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#087F75")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F7F6")]),("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),8)]))
    doc.build([Paragraph(escape(unit_name),styles["Heading2"]),Paragraph(escape(title),styles["Heading2"]),Paragraph(f"{display(start)} a {display(end)}",styles["Normal"]),Spacer(1,12),table])
    out.seek(0)
    return out

def build_router(current_user,employee_scope):
    router=APIRouter(prefix="/api/expanded-reports")
    @router.get("/export/{format}")
    def export(format:str,request:Request,reference:date,period:str="mensal",user=Depends(current_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        name=db.scalar(select(AccessUnit.name).where(AccessUnit.id==unit))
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
