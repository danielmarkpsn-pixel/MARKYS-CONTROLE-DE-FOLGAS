from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from .database import get_db
from .models import Employee
from .expansion_models import License
from .multiunit_scope import scoped_employee

class LicenseIn(BaseModel):
    employee_id: int = Field(gt=0)
    certificate_date: date | None = None
    start_date: date
    kind: str = Field(pattern="^(MÉDICA|PRÊMIO|NOJO|GALA|OUTRA)$")
    other_kind: str | None = Field(default=None,max_length=100)
    days: int = Field(gt=0,le=36500)

def build_router(current_user, operational_user, employee_scope, audit):
    router = APIRouter(prefix="/api/licenses")
    def serialize(item,name):
        return dict(id=item.id,employee_id=item.employee_id,employee=name,certificate_date=item.certificate_date,start_date=item.start_date,kind=item.kind,days=item.days,expected_return=item.start_date+timedelta(days=item.days))
    @router.get("")
    def list_items(request: Request, user=Depends(current_user), db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        rows=db.execute(select(License,Employee.name).join(Employee,Employee.id==License.employee_id).where(License.access_unit_id==unit,Employee.access_unit_id==unit).order_by(License.start_date.desc(),Employee.name)).all()
        return [serialize(item,name) for item,name in rows]
    def save(payload,request,user,db,item_id=None):
        unit=employee_scope(db,request,user)
        db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"),{"unit":unit})
        employee=scoped_employee(db,payload.employee_id,unit)
        kind=payload.kind
        if kind=="MÉDICA" and payload.certificate_date is None:
            raise HTTPException(422,"Informe a data do documento.")
        if payload.certificate_date and payload.start_date < payload.certificate_date:
            raise HTTPException(422,"O início da licença não pode ser anterior à data do documento.")
        if kind=="OUTRA":
            kind=(payload.other_kind or "").strip().upper()
            if not kind: raise HTTPException(422,"Informe o tipo de licença.")
            if len(kind)>100: raise HTTPException(422,"Tipo de licença muito longo.")
        try:
            payload.start_date+timedelta(days=payload.days)
        except OverflowError:
            raise HTTPException(422,"Data de retorno inválida.")
        values=dict(employee_id=payload.employee_id,certificate_date=payload.certificate_date,start_date=payload.start_date,kind=kind,days=payload.days)
        if item_id is None:
            item=License(access_unit_id=unit,**values)
            db.add(item)
        else:
            item=db.scalar(select(License).where(License.id==item_id,License.access_unit_id==unit))
            if item is None: raise HTTPException(404,"Licença não encontrada.")
            for key,value in values.items(): setattr(item,key,value)
        db.flush()
        audit(db,request,"UPDATE" if item_id else "CREATE","employee_licenses",item.id)
        result=serialize(item,employee.name)
        db.commit()
        return result
    @router.post("",status_code=201)
    def create(payload: LicenseIn,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        return save(payload,request,user,db)
    @router.put("/{item_id}")
    def update(item_id:int,payload: LicenseIn,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        return save(payload,request,user,db,item_id)
    @router.delete("/{item_id}")
    def cancel(item_id:int,request: Request,user=Depends(operational_user),db: Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"),{"unit":unit})
        item=db.scalar(select(License).where(License.id==item_id,License.access_unit_id==unit))
        if item is None: raise HTTPException(404,"Licença não encontrada.")
        audit(db,request,"CANCEL","employee_licenses",item.id)
        db.delete(item)
        db.commit()
        return {"ok":True}
    return router
