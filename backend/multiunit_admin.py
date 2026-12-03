"""Administrative endpoints for staging. Mount only after tenant isolation is ready."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import get_db

class UnitIn(BaseModel):
    name: str = Field(min_length=2, max_length=255)

class AccountIn(BaseModel):
    cpf: str = Field(min_length=11, max_length=14)
    password: str = Field(min_length=12, max_length=256)
    unit_id: int = Field(gt=0)

def build_multiunit_admin_router(admin_user, normalize_cpf, hash_password, audit):
    router = APIRouter(prefix="/api/admin")

    @router.get("/units")
    def list_units(user=Depends(admin_user), db: Session=Depends(get_db)):
        return [dict(row) for row in db.execute(text(
            "SELECT id, name, active FROM access_units ORDER BY name"
        )).mappings()]

    @router.post("/units", status_code=201)
    def create_unit(payload: UnitIn, request: Request, user=Depends(admin_user), db: Session=Depends(get_db)):
        name = " ".join(payload.name.split()).upper()
        if len(name) < 2:
            raise HTTPException(422, "Informe o nome da unidade.")
        try:
            row = db.execute(text(
                "INSERT INTO access_units(name, active) VALUES (:name, TRUE) RETURNING id, name, active"
            ), {"name": name}).mappings().one()
            result = dict(row)
            for name, description, validity in (
                ("Ação", "Folga por participação em ação", 45),
                ("TRE", "Folga relacionada ao TRE", 1825),
                ("Campanha", "Folga por campanha", 45),
                ("Natalícia", "Folga natalícia", 365),
                ("Doação de Sangue", "Folga por doação de sangue", 45),
            ):
                db.execute(text("""
                    INSERT INTO leave_types(name, description, days_validity, active, access_unit_id)
                    VALUES (:name, :description, :validity, TRUE, :unit)
                """), {"name": name, "description": description, "validity": validity, "unit": result["id"]})
            audit(db, request, "CREATE", "access_unit", result["id"], result["name"])
            db.commit()
            return result
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Esta unidade já existe.")

    @router.put("/units/{unit_id}")
    def rename_unit(unit_id:int,payload:UnitIn,request:Request,user=Depends(admin_user),db:Session=Depends(get_db)):
        name=" ".join(payload.name.split()).upper()
        if len(name)<2: raise HTTPException(422,"Informe o nome da unidade.")
        try:
            row=db.execute(text("UPDATE access_units SET name=:name WHERE id=:id RETURNING id"),{"name":name,"id":unit_id}).first()
            if row is None: raise HTTPException(404,"Unidade não encontrada.")
            audit(db,request,"UPDATE","access_unit",unit_id,name)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"Esta unidade já existe.")
        return {"ok":True}

    @router.delete("/units/{unit_id}")
    def delete_unit(unit_id:int, request:Request, confirmation:str="", user=Depends(admin_user), db:Session=Depends(get_db)):
        db.execute(text("SELECT pg_advisory_xact_lock(72631041)"))
        unit=db.execute(text("SELECT name FROM access_units WHERE id=:id FOR UPDATE"),{"id":unit_id}).scalar_one_or_none()
        if unit is None: raise HTTPException(404,"Unidade não encontrada.")
        if confirmation!=unit: raise HTTPException(422,"Confirme o nome exato da unidade.")
        replacement=db.execute(text("SELECT id FROM access_units WHERE id<>:id AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE"),{"id":unit_id}).scalar_one_or_none()
        if replacement is None: raise HTTPException(409,"Cadastre outra unidade antes de excluir a última unidade ativa.")
        try:
            for table in ("vacation_allocations","vacation_requests","vacation_periods","employee_licenses","calendar_notices","leave_history","bank_hour_entries","leave_grants","leave_limits","employees","leave_types","users"):
                db.execute(text(f"DELETE FROM {table} WHERE access_unit_id=:id"),{"id":unit_id})
            db.execute(text("UPDATE audit_logs SET access_unit_id=NULL WHERE access_unit_id=:id"),{"id":unit_id})
            db.execute(text("UPDATE multiunit_migration SET initial_unit_id=:replacement WHERE initial_unit_id=:id"),{"id":unit_id,"replacement":replacement})
            db.execute(text("DELETE FROM access_units WHERE id=:id"),{"id":unit_id})
            audit(db,request,"DELETE","access_unit",unit_id,unit)
            db.commit()
            if request.session.get("selected_unit_id")==unit_id: request.session["selected_unit_id"]=replacement
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"Não foi possível excluir os vínculos da unidade.")
        return {"ok":True}

    @router.post("/accounts", status_code=201)
    def create_account(payload: AccountIn, request: Request, user=Depends(admin_user), db: Session=Depends(get_db)):
        cpf = normalize_cpf(payload.cpf)
        unit = db.execute(text(
            "SELECT id FROM access_units WHERE id=:id AND active=TRUE FOR SHARE"
        ), {"id": payload.unit_id}).scalar_one_or_none()
        if unit is None:
            raise HTTPException(422, "Selecione uma unidade ativa.")
        try:
            row = db.execute(text("""
                INSERT INTO users(username, password_hash, role, active, created_at, access_unit_id)
                VALUES (:cpf, :password, 'usuario', TRUE, CURRENT_TIMESTAMP, :unit)
                RETURNING id, username, role, active, access_unit_id
            """), {"cpf": cpf, "password": hash_password(payload.password), "unit": unit}).mappings().one()
            result = dict(row)
            audit(db, request, "CREATE", "user", result["id"], "usuario")
            db.commit()
            return result
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "CPF já cadastrado.")

    return router
