"""Offline document catalog: metadata only; no uploads or attachments."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from .database import engine, get_db

class DocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    category: str = Field(min_length=1, max_length=80)
    kind: str = Field(default="OUTROS", pattern="^(PDF|WORD|EXCEL|OUTROS)$")
    description: str | None = Field(default=None, max_length=1000)

class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)

class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)

def build_router(current_user, admin_user, audit):
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS institutional_document_groups (
            name VARCHAR(80) PRIMARY KEY
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS institutional_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title VARCHAR(160) NOT NULL,
            category VARCHAR(80) NOT NULL,
            kind VARCHAR(10) NOT NULL DEFAULT 'OUTROS',
            description VARCHAR(1000),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""))
        for group in ("ADMINISTRAÇÃO", "NOTIFICAÇÕES"):
            conn.execute(text("INSERT OR IGNORE INTO institutional_document_groups(name) VALUES (:name)"), {"name": group})
    router=APIRouter(prefix="/api/documents")

    @router.get("/groups")
    def groups(user=Depends(current_user),db=Depends(get_db)):
        return list(db.execute(text("SELECT name FROM institutional_document_groups ORDER BY name")).scalars())

    @router.post("/groups",status_code=201)
    def create_group(payload:GroupIn,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        name=payload.name.strip().upper()
        if not name: raise HTTPException(422,"Informe a classificação.")
        if db.scalar(text("SELECT name FROM institutional_document_groups WHERE name=:name"),{"name":name}):
            raise HTTPException(409,"Classificação já cadastrada.")
        db.execute(text("INSERT INTO institutional_document_groups(name) VALUES(:name)"),{"name":name})
        audit(db,request,"CREATE","document_group",None,name)
        db.commit()
        return {"name":name}

    @router.get("")
    def listing(user=Depends(current_user),db=Depends(get_db)):
        return [dict(row) for row in db.execute(text("""SELECT id,title,category,kind,description,created_at
            FROM institutional_documents ORDER BY title,id""")).mappings()]

    @router.post("",status_code=201)
    def create(payload:DocumentIn,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        values=payload.model_dump()
        values["title"]=values["title"].strip()
        values["category"]=values["category"].strip().upper()
        values["description"]=(values["description"] or "").strip() or None
        if not values["title"]: raise HTTPException(422,"Informe o título.")
        if not db.scalar(text("SELECT name FROM institutional_document_groups WHERE name=:name"),{"name":values["category"]}):
            raise HTTPException(422,"Selecione uma classificação cadastrada.")
        item=db.execute(text("""INSERT INTO institutional_documents(title,category,kind,description)
            VALUES (:title,:category,:kind,:description) RETURNING id"""),values).scalar_one()
        audit(db,request,"CREATE","document",item,values["title"])
        db.commit()
        return {"id":item}

    @router.patch("/{item_id}")
    def rename(item_id:int,payload:TitleIn,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        title=payload.title.strip()
        if not title: raise HTTPException(422,"Informe o título.")
        item=db.execute(text("UPDATE institutional_documents SET title=:title WHERE id=:id RETURNING id"),{"title":title,"id":item_id}).scalar_one_or_none()
        if item is None: raise HTTPException(404,"Documento não encontrado.")
        audit(db,request,"UPDATE","document",item_id,title)
        db.commit()
        return {"ok":True}

    @router.delete("/{item_id}")
    def remove(item_id:int,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        title=db.execute(text("DELETE FROM institutional_documents WHERE id=:id RETURNING title"),{"id":item_id}).scalar_one_or_none()
        if title is None: raise HTTPException(404,"Documento não encontrado.")
        audit(db,request,"DELETE","document",item_id,title)
        db.commit()
        return {"ok":True}

    return router
