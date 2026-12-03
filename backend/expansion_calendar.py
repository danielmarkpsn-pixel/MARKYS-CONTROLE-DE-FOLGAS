from datetime import date, timedelta
from calendar import monthrange
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from .database import get_db
from .models import Employee
from .expansion_models import CalendarNotice
from .expansion_reports import collect

class NoticeIn(BaseModel):
    event_date: date
    title: str = Field(min_length=1,max_length=160)
    description: str | None = Field(default=None,max_length=4000)
    kind: str = Field(default="LEMBRETE",pattern="^(AVISO|LEMBRETE)$")

def notice_dict(n):
    return dict(id=n.id,kind=n.kind,title=n.title,description=n.description,start=n.event_date,end=n.event_date,editable=True)

def calendar_events(db,unit,start,end):
    groups=collect(db,unit,start,end)
    events=[]
    for key,rows in groups.items():
        for r in rows:
            final=r["data_final"] if key=="ferias" else r["retorno_previsto"]-timedelta(days=1) if key=="licencas" else r["data_inicio"]
            events.append(dict(id=r["id"],kind=key.upper(),title=r["funcionario"],employee_id=None,start=r["data_inicio"],end=final,editable=False,status=r.get("situacao"),detail=r.get("tipo")))
    employees=db.scalars(select(Employee).where(Employee.access_unit_id==unit,Employee.active.is_(True),Employee.birth_date.is_not(None))).all()
    for employee in employees:
        for year in range(start.year,end.year+1):
            try:
                birthday=employee.birth_date.replace(year=year)
            except ValueError:
                birthday=date(year,2,28)
            if start<=birthday<=end:
                events.append(dict(id=employee.id,kind="ANIVERSARIO",title=employee.name,start=birthday,end=birthday,editable=False))
    notices=db.scalars(select(CalendarNotice).where(CalendarNotice.access_unit_id==unit,CalendarNotice.event_date.between(start,end))).all()
    events.extend(notice_dict(n) for n in notices)
    return sorted(events,key=lambda e:(e["start"],e["kind"],e["title"].casefold(),e["id"]))

def build_router(current_user,operational_user,employee_scope,audit):
    router=APIRouter(prefix="/api/expanded-calendar")
    @router.get("")
    def month(request:Request,year:int,month:int,user=Depends(current_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        try:
            start=date(year,month,1)
            end=date(year,month,monthrange(year,month)[1])
        except (ValueError,OverflowError):
            raise HTTPException(422,"Mês ou ano inválido.")
        return dict(start=start,end=end,events=calendar_events(db,unit,start,end))
    def save(payload,request,user,db,item_id=None):
        unit=employee_scope(db,request,user)
        db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"),{"unit":unit})
        values=payload.model_dump()
        values["title"]=values["title"].strip()
        if not values["title"]:
            raise HTTPException(422,"Informe o título.")
        if item_id is None:
            item=CalendarNotice(access_unit_id=unit,**values)
            db.add(item)
        else:
            item=db.scalar(select(CalendarNotice).where(CalendarNotice.id==item_id,CalendarNotice.access_unit_id==unit))
            if item is None:
                raise HTTPException(404,"Aviso ou lembrete não encontrado.")
            for key,value in values.items():
                setattr(item,key,value)
        db.flush()
        audit(db,request,"UPDATE" if item_id else "CREATE","calendar_notices",item.id)
        result=notice_dict(item)
        db.commit()
        return result
    @router.post("/notices",status_code=201)
    def create(payload:NoticeIn,request:Request,user=Depends(operational_user),db:Session=Depends(get_db)):
        return save(payload,request,user,db)
    @router.put("/notices/{item_id}")
    def update(item_id:int,payload:NoticeIn,request:Request,user=Depends(operational_user),db:Session=Depends(get_db)):
        return save(payload,request,user,db,item_id)
    @router.delete("/notices/{item_id}")
    def remove(item_id:int,request:Request,user=Depends(operational_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"),{"unit":unit})
        item=db.scalar(select(CalendarNotice).where(CalendarNotice.id==item_id,CalendarNotice.access_unit_id==unit))
        if item is None:
            raise HTTPException(404,"Aviso ou lembrete não encontrado.")
        audit(db,request,"DELETE","calendar_notices",item.id)
        db.delete(item)
        db.commit()
        return {"ok":True}
    return router
