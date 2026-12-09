from datetime import date, timedelta
from calendar import monthrange
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .database import get_db
from .models import Employee, LeaveHistory
from .expansion_models import VacationRequest, VacationPeriod, VacationAllocation, License

def bounds(reference, period):
    if period == "diario":
        return reference, reference
    if period == "semanal":
        start = reference - timedelta(days=reference.weekday())
        return start, start + timedelta(days=6)
    if period == "mensal":
        return reference.replace(day=1), reference.replace(day=monthrange(reference.year, reference.month)[1])
    if period == "anual":
        return reference.replace(month=1, day=1), reference.replace(month=12, day=31)
    raise HTTPException(422, "Período inválido.")

def collect(db, unit, start, end):
    result = {"ferias": [], "folgas": [], "licencas": []}
    def employees(model):
        return select(model, Employee).join(Employee, Employee.id == model.employee_id).where(model.access_unit_id == unit, Employee.access_unit_id == unit)
    for v, e in db.execute(employees(VacationRequest).where(func.coalesce(VacationRequest.actual_start, VacationRequest.planned_start) <= end)):
        initial = v.actual_start or v.planned_start
        final = initial + timedelta(days=v.requested_days - 1)
        if final < start:
            continue
        periods = db.scalars(select(VacationPeriod).where(VacationPeriod.access_unit_id == unit, VacationPeriod.employee_id == e.id).order_by(VacationPeriod.start_year)).all()
        used = db.scalar(select(func.coalesce(func.sum(VacationAllocation.days), 0)).join(VacationRequest, VacationRequest.id == VacationAllocation.request_id).where(VacationAllocation.access_unit_id == unit, VacationAllocation.employee_id == e.id, VacationRequest.actual_start.is_not(None))) or 0
        allocated = db.execute(select(VacationPeriod.start_year, VacationAllocation.days).join(VacationAllocation, VacationAllocation.period_id == VacationPeriod.id).where(VacationAllocation.access_unit_id == unit, VacationAllocation.request_id == v.id, VacationPeriod.access_unit_id == unit)).all()
        total = sum(p.entitlement_days for p in periods)
        result["ferias"].append(dict(id=v.id, funcionario=e.name, categoria=e.category, quantidade_periodos=len(periods), periodos=", ".join(f"{p.start_year}-{p.start_year+1}" for p in periods), periodos_solicitados=", ".join(f"{y}-{y+1}: {d} dias" for y,d in sorted(allocated)), data_prevista=v.planned_start, dias_direito=total, dias_solicitados=v.requested_days, data_usufruto=v.actual_start, data_final=final, saldo_atual=total-int(used), situacao="PROGRAMADA" if v.actual_start is None else "USUFRUTO REGISTRADO", data_inicio=initial))
    for h,e in db.execute(employees(LeaveHistory).where(LeaveHistory.leave_date.between(start,end))):
        result["folgas"].append(dict(id=h.id, employee_id=e.id, funcionario=e.name, categoria=e.category, tipo=h.grant.leave_type.name, data_inicio=h.leave_date, data_solicitacao=h.requested_at, quantidade=float(h.amount), turno=h.shift, registrado_por=h.created_by, data_evento=h.grant.event_date, validade=h.grant.event_date+timedelta(days=h.grant.leave_type.days_validity)))
    for l,e in db.execute(employees(License).where(License.start_date <= end)):
        expected = l.start_date + timedelta(days=l.days)
        if expected <= start:
            continue
        result["licencas"].append(dict(id=l.id, funcionario=e.name, categoria=e.category, data_atestado=l.certificate_date, data_inicio=l.start_date, tipo=l.kind, dias=l.days, retorno_previsto=expected))
    for rows in result.values():
        rows.sort(key=lambda r: (r["data_inicio"], r["funcionario"].casefold(), r["id"]))
    return result

def build_router(current_user, employee_scope):
    router = APIRouter(prefix="/api/expanded-reports")
    @router.get("")
    def report(request: Request, reference: date, period: str = "mensal", user=Depends(current_user), db: Session=Depends(get_db)):
        unit = employee_scope(db, request, user)
        try:
            start,end = bounds(reference,period)
        except OverflowError:
            raise HTTPException(422,"Data de referência inválida.")
        groups = collect(db,unit,start,end)
        return dict(inicio=start,fim=end,periodo=period,totais={key:len(rows) for key,rows in groups.items()},**groups)
    return router
