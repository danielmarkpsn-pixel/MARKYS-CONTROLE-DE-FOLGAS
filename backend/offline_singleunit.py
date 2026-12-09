"""Single-unit SQLite scope, no tenancy or online services."""
from fastapi import HTTPException
from .models import Employee
def employee_scope(db, request, user):
    return 1
def scoped_employee(db, employee_id, unit=1):
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Funcionário não encontrado.")
    return employee
