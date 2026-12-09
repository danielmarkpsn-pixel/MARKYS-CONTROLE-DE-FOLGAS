"""Isolated end-to-end check for the offline SQLite expansion.

Runs in a separate Python process so the older tests' import-time DB settings
cannot influence the migration and login checks.
"""
import os
import subprocess
import sys
from pathlib import Path

def test_offline_sqlite_expansion(tmp_path):
    database=tmp_path/"existing_markys.db"
    env=os.environ.copy()
    env.update({
        "DATABASE_URL":"sqlite:///"+database.as_posix(),
        "XDG_DATA_HOME":str(tmp_path),
        "ADMIN_USERNAME":"offline-admin",
        "ADMIN_PASSWORD":"TesteOffline123!",
        "APP_SECRET_KEY":"local-test-secret-32-character-minimum-12345",
        "APP_ENV":"development",
        "COOKIE_HTTPS_ONLY":"false",
    })
    code=r'''
from datetime import date
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import inspect,select
from backend.main import app,hash_password,verify_password,seed_admin
from backend.database import engine,SessionLocal
from backend.models import Employee, User
assert engine.dialect.name=="sqlite"
tables=set(inspect(engine).get_table_names())
assert {"vacation_periods","vacation_requests","vacation_allocations","employee_licenses","calendar_notices","institutional_documents"}.issubset(tables),tables
assert "access_units" not in tables,tables
with TestClient(app) as client:
    login=client.post("/api/auth/login",json={"username":"offline-admin","password":"TesteOffline123!"})
    assert login.status_code==200,login.text
    employee=client.post("/api/employees",json={"name":"TESTE FUNCIONÁRIO OFFLINE","registration":"OFFLINE-TEST-0001","category":"TESTES"})
    assert employee.status_code==201,employee.text
    employee_id=employee.json()["id"]
    period=client.post("/api/vacations/periods",json={"employee_id":employee_id,"start_year":2025,"quantity":1})
    assert period.status_code==201,period.text
    vacation=client.post("/api/vacations",json={"employee_id":employee_id,"planned_start":"2026-12-01","requested_days":5})
    assert vacation.status_code==201,vacation.text
    license_response=client.post("/api/licenses",json={"employee_id":employee_id,"certificate_date":"2026-12-01","start_date":"2026-12-02","kind":"MÉDICA","days":3})
    assert license_response.status_code==201,license_response.text
    assert len(client.get("/api/vacations").json())==1
    assert len(client.get("/api/licenses").json())==1
    assert client.get("/api/expanded-calendar",params={"year":2026,"month":12}).status_code==200
    assert client.get("/api/expanded-dashboard",params={"reference":"2026-12-02"}).status_code==200
    report=client.get("/api/expanded-reports",params={"reference":"2026-12-02","period":"mensal"})
    assert report.status_code==200,report.text
    assert len(report.json()["ferias"])==1
    assert len(report.json()["licencas"])==1
    pdf=client.get("/api/expanded-reports/export/pdf",params={"reference":"2026-12-02","period":"mensal"})
    assert pdf.status_code==200,pdf.text
    assert pdf.content.startswith(b"%PDF-"),pdf.content[:30]
    document=client.post("/api/documents",json={"title":"ATESTADO DE REFERÊNCIA","category":"ADMINISTRAÇÃO","kind":"PDF","description":"Somente metadados"})
    assert document.status_code==201,document.text
    docs=client.get("/api/documents").json()
    assert len(docs)==1 and docs[0]["title"]=="ATESTADO DE REFERÊNCIA" and "content" not in docs[0]
    assert client.get("/api/admin/units").status_code==404
    kind=client.post("/api/leave-types",json={"name":"TESTE FOLGA OFFLINE","days_validity":45})
    assert kind.status_code==201,kind.text
    grant=client.post("/api/grants",json={"employee_id":employee_id,"leave_type_id":kind.json()["id"],"event_date":"2026-12-01","quantity":2})
    assert grant.status_code==201,grant.text
    batch=client.post("/api/history/batch",json={"grant_id":grant.json()["id"],"leave_dates":["2026-12-10","2026-12-11"],"requested_at":"2026-12-05","quantity":0.5,"shift":"MANHÃ"})
    assert batch.status_code==201,batch.text
    assert len(batch.json()["ids"])==2
    duplicate=client.post("/api/history/batch",json={"grant_id":grant.json()["id"],"leave_dates":["2026-12-11","2026-12-12"],"quantity":0.5,"shift":"MANHÃ"})
    assert duplicate.status_code==409,duplicate.text
    history=client.get("/api/history").json()
    assert len([h for h in history if h["employee_id"]==employee_id])==2
    with SessionLocal() as db:
        user=db.scalar(select(User).where(User.username=="offline-admin"))
        user.password_hash=hash_password("NovaSenhaTeste123!")
        db.commit()
    seed_admin()
    with SessionLocal() as db:
        user=db.scalar(select(User).where(User.username=="offline-admin"))
        assert verify_password("NovaSenhaTeste123!",user.password_hash),"Startup reset an existing local password"
        assert db.get(Employee,employee_id).name=="TESTE FUNCIONÁRIO OFFLINE"
'''
    result=subprocess.run([sys.executable,"-c",code],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True,timeout=120)
    assert result.returncode==0,result.stdout+"\n"+result.stderr
