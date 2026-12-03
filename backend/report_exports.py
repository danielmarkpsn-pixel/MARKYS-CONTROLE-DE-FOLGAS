from datetime import date, datetime, timedelta
import csv
from io import StringIO
from io import BytesIO
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer, PageBreak
from .database import get_db
from .models import AccessUnit
from .expansion_reports import bounds, collect

COLUMNS = {
    "ferias": [("funcionario","Funcionário"),("categoria","Categoria"),("quantidade_periodos","Qtd. períodos"),("periodos","Períodos"),("periodos_solicitados","Períodos solicitados"),("data_prevista","Data prevista"),("dias_direito","Dias de direito"),("dias_solicitados","Dias solicitados"),("data_usufruto","Usufruto"),("data_final","Data final"),("saldo_atual","Saldo atual"),("situacao","Situação"),("data_inicio","Início considerado")],
    "folgas": [("funcionario","Funcionário"),("categoria","Categoria"),("tipo","Tipo"),("data_inicio","Data de gozo"),("data_solicitacao","Solicitação"),("quantidade","Quantidade"),("turno","Turno"),("registrado_por","Registrado por"),("data_evento","Evento"),("validade","Validade")],
    "licencas": [("funcionario","Funcionário"),("categoria","Categoria"),("data_atestado","Atestado"),("data_inicio","Início"),("tipo","Tipo"),("dias","Dias"),("retorno_previsto","Retorno previsto")],
}
LABELS = {"ferias":"FÉRIAS","folgas":"FOLGAS","licencas":"LICENÇAS"}

def display(value):
    if value is None: return "—"
    if isinstance(value,(date,datetime)): return value.strftime("%d/%m/%Y")
    return str(value)

def make_excel(groups, unit_name, start, end):
    book=Workbook()
    book.remove(book.active)
    for key, columns in COLUMNS.items():
        sheet=book.create_sheet(LABELS[key])
        sheet.append([unit_name])
        sheet["A1"].data_type="s"
        sheet.append([f"Período: {display(start)} a {display(end)}"])
        sheet.append([f"Total de registros: {len(groups[key])}"])
        sheet.append([label for _,label in columns])
        for row in groups[key]:
            sheet.append([row.get(field) for field,_ in columns])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value,str): cell.data_type="s"
                if isinstance(cell.value,(date,datetime)): cell.number_format="dd/mm/yyyy"
                cell.alignment=Alignment(vertical="top",wrap_text=True)
        for cell in sheet[4]:
            cell.fill=PatternFill("solid",fgColor="159C91")
            cell.font=Font(color="FFFFFF",bold=True)
            cell.alignment=Alignment(wrap_text=True)
        sheet.row_dimensions[4].height=30
        for i,(field,label) in enumerate(columns,1):
            width=max([len(label)]+[len(display(r.get(field))) for r in groups[key]])
            sheet.column_dimensions[get_column_letter(i)].width=min(48,max(14,width+2))
        sheet.freeze_panes="A5"
        sheet.auto_filter.ref=f"A4:{get_column_letter(len(columns))}{sheet.max_row}"
        sheet.sheet_properties.pageSetUpPr.fitToPage=True
        sheet.page_setup.orientation="landscape"
        sheet.page_setup.paperSize=sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth=1
        sheet.page_setup.fitToHeight=0
        sheet.print_title_rows="1:4"
    out=BytesIO()
    book.save(out)
    out.seek(0)
    return out

def make_pdf(groups, unit_name, start, end):
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=24,rightMargin=24,topMargin=44,bottomMargin=32)
    styles=getSampleStyleSheet()
    cell=ParagraphStyle("Cell",fontName="Helvetica",fontSize=7,leading=9,splitLongWords=True)
    head=ParagraphStyle("Head",parent=cell,fontName="Helvetica-Bold",textColor=colors.white)
    story=[]
    for index,(key,columns) in enumerate(COLUMNS.items()):
        if index: story.append(PageBreak())
        story.append(Paragraph(f"{LABELS[key]} — {len(groups[key])} registros",styles["Heading2"]))
        story.append(Spacer(1,8))
        if not groups[key]:
            story.append(Paragraph("Nenhum registro no período.",styles["Normal"]))
            continue
        rows=[[Paragraph(escape(label),head) for _,label in columns]]
        for row in groups[key]:
            rows.append([Paragraph(escape(display(row.get(field))),cell) for field,_ in columns])
        weights=[2.1 if field=="funcionario" else 1.5 if field in ("periodos","periodos_solicitados","categoria","situacao") else 1 for field,_ in columns]
        table=LongTable(rows,colWidths=[doc.width*w/sum(weights) for w in weights],repeatRows=1,splitByRow=1,splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#159C91")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F7F6")]),("VALIGN",(0,0),(-1,-1),"TOP"),("GRID",(0,0),(-1,-1),0.25,colors.HexColor("#C9D8D8")),("LEFTPADDING",(0,0),(-1,-1),3),("RIGHTPADDING",(0,0),(-1,-1),3)]))
        story.append(table)
    def page(canvas,doc):
        width,height=landscape(A4)
        canvas.setFont("Helvetica-Bold",10)
        canvas.drawString(24,height-20,unit_name[:120])
        canvas.setFont("Helvetica",8)
        canvas.drawString(24,height-32,f"MARKYS | {display(start)} a {display(end)}")
        canvas.drawRightString(width-24,16,f"Página {doc.page}")
    doc.build(story,onFirstPage=page,onLaterPages=page)
    out.seek(0)
    return out

def unified_rows(groups):
    rows=[]
    for key,items in groups.items():
        for item in items:
            start=item["data_inicio"]
            end=item["data_final"] if key=="ferias" else item["retorno_previsto"]-timedelta(days=1) if key=="licencas" else start
            rows.append((item["funcionario"],LABELS[key],start,end))
    return sorted(rows,key=lambda r:(r[0].casefold(),r[2],r[1]))

def make_csv(groups):
    out=StringIO()
    writer=csv.writer(out,delimiter=";")
    writer.writerow(["Nome","Tipo","Data inicial","Data final"])
    for row in unified_rows(groups):
        values=[display(v) for v in row]
        if values[0].lstrip().startswith(("=","+","-","@")): values[0]="'"+values[0]
        writer.writerow(values)
    return BytesIO(out.getvalue().encode("utf-8-sig"))

def make_list_pdf(groups,unit_name,start,end):
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=30,rightMargin=30,topMargin=30,bottomMargin=30)
    styles=getSampleStyleSheet()
    cell=ParagraphStyle("ListCell",fontName="Helvetica",fontSize=10,leading=13)
    head=ParagraphStyle("ListHead",parent=cell,fontName="Helvetica-Bold",textColor=colors.white)
    rows=[[Paragraph(x,head) for x in ("Nome","Tipo","Data inicial","Data final")]]
    rows.extend([[Paragraph(escape(display(v)),cell) for v in row] for row in unified_rows(groups)])
    table=LongTable(rows,colWidths=[doc.width*x for x in (.46,.20,.17,.17)],repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#087F75")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F0F7F6")]),("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),8)]))
    doc.build([Paragraph(escape(unit_name),styles["Heading2"]),Paragraph(f"Relatório | {display(start)} a {display(end)}",styles["Normal"]),Spacer(1,12),table])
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
        if format not in ("pdf","xlsx","csv"): raise HTTPException(422,"Formato inválido.")
        groups=collect(db,unit,start,end)
        out=make_list_pdf(groups,name,start,end) if format=="pdf" else make_csv(groups) if format=="csv" else make_excel(groups,name,start,end)
        media="application/pdf" if format=="pdf" else "text/csv; charset=utf-8" if format=="csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return StreamingResponse(out,media_type=media,headers={"Content-Disposition":f"attachment; filename=markys-{period}-{start}.{format}","Cache-Control":"no-store"})
    return router
