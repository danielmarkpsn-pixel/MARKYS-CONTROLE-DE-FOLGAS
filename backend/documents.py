import base64
import binascii
import io
import zipfile
from pathlib import PurePath
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from .database import engine, get_db

MAX_SIZE = 10 * 1024 * 1024
TYPES = {".pdf":"application/pdf",".doc":"application/msword",".xls":"application/vnd.ms-excel",".docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",".xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}

class DocumentIn(BaseModel):
    title: str = Field(min_length=1,max_length=160)
    category: str = Field(default="Outros",max_length=80)
    filename: str = Field(min_length=1,max_length=240)
    content: str = Field(max_length=13981016)

def build_router(current_user, admin_user, audit):
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS institutional_documents (
            id BIGSERIAL PRIMARY KEY, title VARCHAR(160) NOT NULL,
            category VARCHAR(80) NOT NULL, filename VARCHAR(240) NOT NULL,
            mime VARCHAR(120) NOT NULL, content BYTEA NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now())"""))
    router = APIRouter(prefix="/api/documents")

    @router.get("")
    def listing(user=Depends(current_user),db=Depends(get_db)):
        return [dict(r) for r in db.execute(text("SELECT id,title,category,filename,mime,octet_length(content) AS size,created_at FROM institutional_documents ORDER BY title,id")).mappings()]

    @router.post("")
    def upload(payload: DocumentIn,request: Request,user=Depends(admin_user),db=Depends(get_db)):
        name=PurePath(payload.filename.replace(chr(92),"/")).name
        ext=PurePath(name).suffix.lower()
        if ext not in TYPES or not payload.title.strip() or any(ord(c)<32 for c in name):
            raise HTTPException(422,"Arquivo ou título inválido.")
        try:
            data=base64.b64decode(payload.content,validate=True)
        except (ValueError,binascii.Error):
            raise HTTPException(422,"Arquivo inválido.")
        if not data or len(data)>MAX_SIZE:
            raise HTTPException(413,"Limite de 10 MB por arquivo.")
        valid=False
        if ext==".pdf":
            valid=data.startswith(b"%PDF-")
        elif ext in (".doc",".xls"):
            valid=data.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
        else:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    names=set(z.namelist())
                    valid="[Content_Types].xml" in names and ("word/document.xml" if ext==".docx" else "xl/workbook.xml") in names and not any(n.lower().endswith("vbaproject.bin") for n in names)
            except (ValueError,zipfile.BadZipFile):
                pass
        if not valid:
            raise HTTPException(422,"Conteúdo incompatível com o formato.")
        item=db.execute(text("INSERT INTO institutional_documents(title,category,filename,mime,content) VALUES(:title,:category,:filename,:mime,:content) RETURNING id"),dict(title=payload.title.strip(),category=payload.category.strip() or "Outros",filename=name,mime=TYPES[ext],content=data)).scalar_one()
        audit(db,request,"CREATE","document",item,payload.title.strip())
        db.commit()
        return {"id":item}

    @router.get("/{item_id}/file")
    def download(item_id:int,user=Depends(current_user),db=Depends(get_db)):
        item=db.execute(text("SELECT filename,mime,content FROM institutional_documents WHERE id=:id"),{"id":item_id}).mappings().first()
        if not item:
            raise HTTPException(404,"Documento não encontrado.")
        disposition="inline" if item["mime"]=="application/pdf" else "attachment"
        return Response(bytes(item["content"]),media_type=item["mime"],headers={"Content-Disposition":disposition+"; filename*=UTF-8''"+quote(item["filename"],safe=""),"Cache-Control":"no-store","Content-Security-Policy":"sandbox; default-src 'none'"})

    @router.delete("/{item_id}")
    def remove(item_id:int,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        title=db.execute(text("DELETE FROM institutional_documents WHERE id=:id RETURNING title"),{"id":item_id}).scalar_one_or_none()
        if title is None:
            raise HTTPException(404,"Documento não encontrado.")
        audit(db,request,"DELETE","document",item_id,title)
        db.commit()
        return {"ok":True}
    return router
