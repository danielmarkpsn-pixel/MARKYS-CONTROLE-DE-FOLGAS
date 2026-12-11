from datetime import date, timedelta
from calendar import monthrange
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .database import get_db
from .models import Employee, LeaveHistory
from .expansion_models import VacationRequest, License, CalendarNotice

def build_router(current_user, employee_scope):
    router=APIRouter(prefix="/api/expanded-dashboard")
    @router.get("")
    def daily(request:Request, reference:date, user=Depends(current_user), db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        employees=db.scalars(select(Employee).where(Employee.access_unit_id==unit,Employee.active.is_(True))).all()
        names={e.id:e for e in employees}
        vacations=[]
        licenses=[]
        off=set(db.scalars(select(LeaveHistory.employee_id).where(LeaveHistory.access_unit_id==unit,LeaveHistory.leave_date==reference)))
        for v in db.scalars(select(VacationRequest).where(VacationRequest.access_unit_id==unit,func.coalesce(VacationRequest.actual_start,VacationRequest.planned_start)<=reference)):
            start=v.actual_start or v.planned_start
            if v.employee_id in names and 0 <= (reference-start).days < v.requested_days:
                e=names[v.employee_id]
                vacations.append(dict(employee_id=e.id,employee=e.name,category=e.category,end=start+timedelta(days=v.requested_days-1)))
        for l in db.scalars(select(License).where(License.access_unit_id==unit,License.start_date<=reference)):
            if l.employee_id in names and (reference-l.start_date).days<l.days:
                e=names[l.employee_id]
                licenses.append(dict(employee_id=e.id,employee=e.name,category=e.category,expected_return=l.start_date+timedelta(days=l.days)))
        absent=off|{v["employee_id"] for v in vacations}|{l["employee_id"] for l in licenses}
        notices=db.scalars(select(CalendarNotice).where(CalendarNotice.access_unit_id==unit,CalendarNotice.event_date>=reference.replace(day=1),CalendarNotice.event_date<=reference.replace(day=monthrange(reference.year,reference.month)[1])).order_by(CalendarNotice.event_date,CalendarNotice.id)).all()
        return dict(available=len(set(names)-absent),vacations=sorted(vacations,key=lambda x:x["employee"].casefold()),licenses=sorted(licenses,key=lambda x:x["employee"].casefold()),notices=[dict(id=n.id,event_date=n.event_date,title=n.title,description=n.description,kind=n.kind) for n in notices])
    return router
