"""Server-side unit resolution. Integrate before enabling multiunit routes."""
from fastapi import HTTPException
from sqlalchemy import text

def resolve_unit(db, request, user, owner_username):
    owner = user.role == "admin" and user.username == owner_username
    if owner:
        unit_id = request.session.get("selected_unit_id")
        if not isinstance(unit_id, int):
            raise HTTPException(409, "Selecione uma unidade de saúde.")
        row = db.execute(text(
            "SELECT id, name FROM access_units WHERE id=:id AND active=TRUE"
        ), {"id": unit_id}).mappings().one_or_none()
    else:
        if user.role != "usuario":
            raise HTTPException(403, "Perfil não autorizado.")
        row = db.execute(text("""
            SELECT a.id, a.name FROM users u
            JOIN access_units a ON a.id=u.access_unit_id
            WHERE u.id=:id AND u.active=TRUE AND a.active=TRUE
        """), {"id": user.id}).mappings().one_or_none()
    if row is None:
        raise HTTPException(403, "Usuário sem unidade ativa.")
    return dict(row)

def select_owner_unit(db, request, user, owner_username, unit_id):
    if user.role != "admin" or user.username != owner_username:
        raise HTTPException(403, "Somente o administrador pode alternar unidades.")
    row = db.execute(text(
        "SELECT id, name FROM access_units WHERE id=:id AND active=TRUE"
    ), {"id": unit_id}).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Unidade não encontrada.")
    request.session["selected_unit_id"] = row["id"]
    return dict(row)

def scoped_employee(db, employee_id, unit_id):
    from .models import Employee
    from sqlalchemy import select
    # The mapped column must be installed by the model integration.
    employee = db.scalar(select(Employee).where(
        Employee.id == employee_id, Employee.access_unit_id == unit_id
    ))
    if employee is None:
        raise HTTPException(404, "Funcionário não encontrado.")
    return employee
