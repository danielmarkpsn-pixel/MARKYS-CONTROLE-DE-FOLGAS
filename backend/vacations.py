from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, text
from sqlalchemy.orm import Session
from .database import get_db
from .models import Employee
from .expansion_models import VacationPeriod as Period, VacationRequest as Vacation, VacationAllocation as Allocation
from .multiunit_scope import scoped_employee

class PeriodIn(BaseModel):
    employee_id: int
    start_year: int = Field(ge=1900, le=9998)
    quantity: int = Field(default=1, ge=1, le=30)

class VacationIn(BaseModel):
    employee_id: int
    planned_start: date
    requested_days: int = Field(ge=1, le=30)
    actual_start: date | None = None

def build_router(current_user, operational_user, employee_scope, audit):
    router = APIRouter(prefix="/api/vacations")
    def lock(db, unit):
        db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"), {"unit":unit})
    def periods(db, unit, employee):
        return db.scalars(select(Period).where(Period.access_unit_id==unit, Period.employee_id==employee).order_by(Period.start_year)).all()
    def totals(db, unit, period):
        rows = db.execute(select(Allocation.days, Vacation.actual_start).join(Vacation, Vacation.id==Allocation.request_id).where(Allocation.access_unit_id==unit, Allocation.period_id==period)).all()
        used = sum(days for days, actual in rows if actual is not None)
        reserved = sum(days for days, actual in rows if actual is None)
        return used, reserved
    @router.get("/periods")
    def list_periods(request: Request, employee_id: int, user=Depends(current_user), db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        scoped_employee(db,employee_id,unit)
        result=[]
        for p in periods(db,unit,employee_id):
            used,reserved=totals(db,unit,p.id)
            result.append(dict(id=p.id,start_year=p.start_year,end_year=p.start_year+1,entitlement_days=p.entitlement_days,used=used,reserved=reserved,balance=p.entitlement_days-used,available=p.entitlement_days-used-reserved))
        return result
    @router.post("/periods",status_code=201)
    def add_periods(payload: PeriodIn, request: Request, user=Depends(operational_user), db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        lock(db,unit)
        scoped_employee(db,payload.employee_id,unit)
        years=set(range(payload.start_year,payload.start_year+payload.quantity))
        if max(years)>9998 or years.intersection(p.start_year for p in periods(db,unit,payload.employee_id)):
            raise HTTPException(409,"Período inválido ou já cadastrado.")
        for year in sorted(years):
            db.add(Period(access_unit_id=unit,employee_id=payload.employee_id,start_year=year,entitlement_days=30))
        audit(db,request,"CREATE","vacation_periods",payload.employee_id)
        db.commit()
        return {"ok":True}
    @router.put("/periods/{period_id}")
    def edit_period(period_id:int,payload:PeriodIn,request:Request,user=Depends(operational_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        lock(db,unit)
        p=db.scalar(select(Period).where(Period.id==period_id,Period.access_unit_id==unit))
        if p is None: raise HTTPException(404,"Período não encontrado.")
        if p.employee_id!=payload.employee_id or payload.quantity!=1:
            raise HTTPException(422,"Edite um período por vez, sem trocar o funcionário.")
        if any(x.id!=p.id and x.start_year==payload.start_year for x in periods(db,unit,p.employee_id)):
            raise HTTPException(409,"Período já cadastrado.")
        p.start_year=payload.start_year
        audit(db,request,"UPDATE","vacation_periods",p.id)
        db.commit()
        return {"ok":True}
    @router.delete("/periods/{period_id}")
    def delete_period(period_id:int,request:Request,user=Depends(operational_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        lock(db,unit)
        p=db.scalar(select(Period).where(Period.id==period_id,Period.access_unit_id==unit))
        if p is None: raise HTTPException(404,"Período não encontrado.")
        if any(totals(db,unit,p.id)):
            raise HTTPException(409,"Cancele as solicitações vinculadas antes de excluir o período.")
        db.delete(p)
        audit(db,request,"DELETE","vacation_periods",period_id)
        db.commit()
        return {"ok":True}
    @router.get("")
    def list_vacations(request: Request, user=Depends(current_user), db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        rows=db.execute(select(Vacation,Employee.name).join(Employee,Employee.id==Vacation.employee_id).where(Vacation.access_unit_id==unit,Employee.access_unit_id==unit).order_by(Vacation.planned_start,Employee.name)).all()
        return [dict(id=v.id,employee_id=v.employee_id,employee=name,planned_start=v.planned_start,requested_days=v.requested_days,actual_start=v.actual_start,end_date=(v.actual_start or v.planned_start)+timedelta(days=v.requested_days-1)) for v,name in rows]
    def save(payload,request,user,db,item_id=None):
        unit=employee_scope(db,request,user)
        lock(db,unit)
        scoped_employee(db,payload.employee_id,unit)
        try:
            for start in (payload.planned_start, payload.actual_start):
                if start is not None:
                    start + timedelta(days=payload.requested_days-1)
        except OverflowError:
            raise HTTPException(422,"Data final inválida.")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        if payload.actual_start and payload.actual_start > datetime.now(ZoneInfo("America/Manaus")).date():
            raise HTTPException(422,"A data efetiva de usufruto não pode ser futura.")
        start=payload.actual_start or payload.planned_start
        end=start+timedelta(days=payload.requested_days-1)
        for existing in db.scalars(select(Vacation).where(Vacation.access_unit_id==unit,Vacation.employee_id==payload.employee_id)):
            if existing.id==item_id: continue
            other=existing.actual_start or existing.planned_start
            if other<=end and other+timedelta(days=existing.requested_days-1)>=start:
                raise HTTPException(409,"Já existe férias no período informado.")
        if item_id is None:
            item=Vacation(access_unit_id=unit,**payload.model_dump())
            db.add(item)
            db.flush()
        else:
            item=db.scalar(select(Vacation).where(Vacation.id==item_id,Vacation.access_unit_id==unit))
            if item is None: raise HTTPException(404,"Solicitação não encontrada.")
            if item.employee_id!=payload.employee_id: raise HTTPException(422,"Não é possível trocar o funcionário.")
            db.execute(delete(Allocation).where(Allocation.request_id==item.id,Allocation.access_unit_id==unit))
            for key,value in payload.model_dump().items(): setattr(item,key,value)
            db.flush()
        remaining=payload.requested_days
        for p in periods(db,unit,payload.employee_id):
            used,reserved=totals(db,unit,p.id)
            take=min(remaining,max(0,p.entitlement_days-used-reserved))
            if take:
                db.add(Allocation(access_unit_id=unit,employee_id=payload.employee_id,request_id=item.id,period_id=p.id,days=take))
                remaining-=take
            if not remaining: break
        if remaining:
            db.rollback()
            raise HTTPException(422,"Saldo disponível insuficiente.")
        audit(db,request,"UPDATE" if item_id else "CREATE","vacation_requests",item.id)
        db.commit()
        return {"id":item.id}
    @router.post("",status_code=201)
    def create(payload: VacationIn,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        return save(payload,request,user,db)
    @router.put("/{item_id}")
    def update(item_id:int,payload: VacationIn,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        return save(payload,request,user,db,item_id)
    @router.delete("/{item_id}")
    def cancel(item_id:int,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        lock(db,unit)
        item=db.scalar(select(Vacation).where(Vacation.id==item_id,Vacation.access_unit_id==unit))
        if item is None: raise HTTPException(404,"Solicitação não encontrada.")
        db.execute(delete(Allocation).where(Allocation.request_id==item.id,Allocation.access_unit_id==unit))
        db.delete(item)
        audit(db,request,"CANCEL","vacation_requests",item_id)
        db.commit()
        return {"ok":True}
    return router
