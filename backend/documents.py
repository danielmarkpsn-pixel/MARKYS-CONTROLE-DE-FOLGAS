import os
import hashlib
import uuid
from functools import lru_cache
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi.responses import RedirectResponse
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

@lru_cache(maxsize=1)
def r2_client():
    return boto3.client("s3", endpoint_url=os.environ["R2_ENDPOINT_URL"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto", config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=20, retries={"max_attempts":2}))

def r2_enabled():
    return bool(os.getenv("VERCEL")) and all(os.getenv(k) for k in ("R2_ENDPOINT_URL","R2_ACCESS_KEY_ID","R2_SECRET_ACCESS_KEY","R2_BUCKET_NAME"))

class DocumentIn(BaseModel):
    title: str = Field(min_length=1,max_length=160)
    category: str = Field(default="Outros",max_length=80)
    filename: str = Field(min_length=1,max_length=240)
    content: str = Field(max_length=13981016)

class GroupIn(BaseModel):
    name: str = Field(min_length=1,max_length=80)

class TitleIn(BaseModel):
    title: str = Field(min_length=1,max_length=160)

def build_router(current_user, admin_user, audit):
    if not os.getenv("VERCEL"):
        with engine.begin() as conn:
            conn.execute(text("""CREATE TABLE IF NOT EXISTS institutional_documents (
                id BIGSERIAL PRIMARY KEY, title VARCHAR(160) NOT NULL,
                category VARCHAR(80) NOT NULL, filename VARCHAR(240) NOT NULL,
                mime VARCHAR(120) NOT NULL, content BYTEA NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now())"""))
            conn.execute(text("CREATE TABLE IF NOT EXISTS institutional_document_groups (name VARCHAR(80) PRIMARY KEY)"))
            conn.execute(text("INSERT INTO institutional_document_groups(name) SELECT DISTINCT category FROM institutional_documents ON CONFLICT DO NOTHING"))
    router = APIRouter(prefix="/api/documents")

    @router.get("/groups")
    def groups(user=Depends(current_user),db=Depends(get_db)):
        return list(db.execute(text("SELECT name FROM institutional_document_groups ORDER BY name")).scalars())

    @router.post("/groups")
    def create_group(payload: GroupIn,request: Request,user=Depends(admin_user),db=Depends(get_db)):
        name=payload.name.strip().upper()
        if not name:
            raise HTTPException(422,"Informe a classificação.")
        result=db.execute(text("INSERT INTO institutional_document_groups(name) VALUES(:name) ON CONFLICT DO NOTHING RETURNING name"),{"name":name}).scalar_one_or_none()
        if result is None:
            raise HTTPException(409,"Classificação já cadastrada.")
        audit(db,request,"CREATE","document_group",None,name)
        db.commit()
        return {"name":name}

    @router.patch("/{item_id}")
    def rename(item_id:int,payload:TitleIn,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        title=payload.title.strip()
        if not title:
            raise HTTPException(422,"Informe a descrição.")
        result=db.execute(text("UPDATE institutional_documents SET title=:title WHERE id=:id RETURNING id"),{"title":title,"id":item_id}).scalar_one_or_none()
        if result is None:
            raise HTTPException(404,"Documento não encontrado.")
        audit(db,request,"UPDATE","document",item_id,title)
        db.commit()
        return {"ok":True}


    @router.get("")
    def listing(user=Depends(current_user),db=Depends(get_db)):
        size_expr = "COALESCE(file_size,octet_length(content))" if r2_enabled() else "octet_length(content)"
        return [dict(r) for r in db.execute(text(f"SELECT id,title,category,filename,mime,{size_expr} AS size,created_at FROM institutional_documents ORDER BY title,id")).mappings()]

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
        category=payload.category.strip()
        if not db.execute(text("SELECT name FROM institutional_document_groups WHERE name=:name"),{"name":category}).scalar_one_or_none():
            raise HTTPException(422,"Selecione uma classificação cadastrada.")
        if r2_enabled():
            key="documents/"+uuid.uuid4().hex+ext
            bucket=os.environ["R2_BUCKET_NAME"]
            try:
                r2_client().put_object(Bucket=bucket,Key=key,Body=data,ContentType=TYPES[ext])
            except ClientError as exc:
                code=str(exc.response.get("Error",{}).get("Code","Unknown"))
                safe_codes={"AccessDenied","InvalidAccessKeyId","SignatureDoesNotMatch","NoSuchBucket","InvalidArgument","InvalidRequest","AuthorizationHeaderMalformed","RequestTimeTooSkewed","NotImplemented","403","404","400"}
                raise HTTPException(502,"Falha no armazenamento R2: "+(code if code in safe_codes else "Erro S3 não identificado.")) from None
            except Exception as exc:
                kind=type(exc).__name__
                safe_kinds={"EndpointConnectionError","ConnectTimeoutError","ReadTimeoutError","SSLError","NoCredentialsError","ParamValidationError","ValueError","InvalidEndpointURL","PartialCredentialsError"}
                raise HTTPException(502,"Falha no armazenamento R2: "+(kind if kind in safe_kinds else "Erro de conexão ou configuração.")) from None
            try:
                item=db.execute(text("INSERT INTO institutional_documents(title,category,filename,mime,content,storage_key,storage_provider,file_size,checksum_sha256,migrated_at) VALUES(:title,:category,:filename,:mime,:content,:key,'r2',:size,:checksum,now()) RETURNING id"),dict(title=payload.title.strip(),category=category,filename=name,mime=TYPES[ext],content=b"",key=key,size=len(data),checksum=hashlib.sha256(data).hexdigest())).scalar_one()
                audit(db,request,"CREATE","document",item,payload.title.strip())
                db.commit()
            except Exception:
                db.rollback()
                # Retain object on ambiguous database commit; reconcile later.
                raise
            return {"id":item}
        item=db.execute(text("INSERT INTO institutional_documents(title,category,filename,mime,content) VALUES(:title,:category,:filename,:mime,:content) RETURNING id"),dict(title=payload.title.strip(),category=category,filename=name,mime=TYPES[ext],content=data)).scalar_one()
        audit(db,request,"CREATE","document",item,payload.title.strip())
        db.commit()
        return {"id":item}

    @router.get("/{item_id}/file")
    def download(item_id:int,user=Depends(current_user),db=Depends(get_db)):
        if r2_enabled():
            meta=db.execute(text("SELECT filename,mime,storage_key,storage_provider FROM institutional_documents WHERE id=:id"),{"id":item_id}).mappings().first()
            if not meta:
                raise HTTPException(404,"Documento não encontrado.")
            if meta["storage_provider"]=="r2":
                disposition="inline" if meta["mime"]=="application/pdf" else "attachment"
                url=r2_client().generate_presigned_url("get_object",Params={"Bucket":os.environ["R2_BUCKET_NAME"],"Key":meta["storage_key"],"ResponseContentDisposition":disposition+"; filename*=UTF-8''"+quote(meta["filename"],safe=""),"ResponseContentType":meta["mime"],"ResponseCacheControl":"no-store"},ExpiresIn=60)
                return RedirectResponse(url,headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})
        item=db.execute(text("SELECT filename,mime,content FROM institutional_documents WHERE id=:id"),{"id":item_id}).mappings().first()
        if not item:
            raise HTTPException(404,"Documento não encontrado.")
        disposition="inline" if item["mime"]=="application/pdf" else "attachment"
        return Response(bytes(item["content"]),media_type=item["mime"],headers={"Content-Disposition":disposition+"; filename*=UTF-8''"+quote(item["filename"],safe=""),"Cache-Control":"no-store","Content-Security-Policy":"sandbox; default-src 'none'"})

    @router.delete("/{item_id}")
    def remove(item_id:int,request:Request,user=Depends(admin_user),db=Depends(get_db)):
        key=None
        if r2_enabled():
            key=db.execute(text("SELECT storage_key FROM institutional_documents WHERE id=:id FOR UPDATE"),{"id":item_id}).scalar_one_or_none()
        title=db.execute(text("DELETE FROM institutional_documents WHERE id=:id RETURNING title"),{"id":item_id}).scalar_one_or_none()
        if title is None:
            raise HTTPException(404,"Documento não encontrado.")
        audit(db,request,"DELETE","document",item_id,title)
        db.commit()
        if key:
            try:
                r2_client().delete_object(Bucket=os.environ["R2_BUCKET_NAME"],Key=key)
            except Exception:
                # Database access is revoked; object cleanup can be retried separately.
                return {"ok":True,"storage_cleanup_pending":True}
        return {"ok":True}
    return router
