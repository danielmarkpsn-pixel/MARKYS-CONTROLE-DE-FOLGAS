import os
import hashlib
from pathlib import PurePosixPath
import base64
import binascii
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from botocore.exceptions import ClientError
from .database import get_db
from .r2_storage import r2_client, r2_enabled

class SaveIn(BaseModel):
    content: str = Field(max_length=2796204)

def build_router(current_user):
    router=APIRouter(prefix="/api/play/retro")
    def bucket():
        if not r2_enabled(): raise HTTPException(503,"Armazenamento indisponível")
        return os.environ["R2_BUCKET_NAME"]
    def library():
        games=[]
        try:
            for page in r2_client().get_paginator("list_objects_v2").paginate(Bucket=bucket(),Prefix="super nintendo/"):
                for obj in page.get("Contents",[]):
                    key=obj["Key"]
                    if not key.lower().endswith((".sfc",".smc")) or not obj.get("Size"): continue
                    games.append({"id":hashlib.sha256(key.encode()).hexdigest(),"title":PurePosixPath(key).stem,"category":"Super Nintendo","rom_key":key,"rom_size":int(obj.get("Size",0))})
        except ClientError:
            raise HTTPException(502,"Não foi possível consultar o catálogo R2")
        return sorted(games,key=lambda g:g["title"].casefold())
    def game(db,game_id):
        row=next((g for g in library() if g["id"]==game_id),None)
        if not row: raise HTTPException(404,"Jogo indisponível")
        return row
    @router.get("")
    def catalog(user=Depends(current_user)):
        return [{k:v for k,v in g.items() if k not in ("rom_key","rom_size")} for g in library()]
    @router.get("/{game_id}/launch")
    def launch(game_id:str,user=Depends(current_user),db=Depends(get_db)):
        row=game(db,game_id)
        # Vercel's HTTP response limit is 4.5 MB. Proxy only smaller ROMs.
        if row["rom_size"] <= 3 * 1024 * 1024:
            return {"title":row["title"],"url":f"/api/play/retro/{game_id}/rom/game.{PurePosixPath(row['rom_key']).suffix.lower().lstrip('.')}","delivery":"same-origin"}
        url=r2_client().generate_presigned_url("get_object",Params={"Bucket":bucket(),"Key":row["rom_key"]},ExpiresIn=300)
        return {"title":row["title"],"url":url,"delivery":"r2"}
    @router.get("/{game_id}/rom/game.{extension}")
    def rom(game_id:str,extension:str,user=Depends(current_user),db=Depends(get_db)):
        row=game(db,game_id)
        if row["rom_size"] > 3 * 1024 * 1024:
            raise HTTPException(413,"ROM acima do limite de transferência da Vercel; use o acesso direto ao R2 ")
        try:
            obj=r2_client().get_object(Bucket=bucket(),Key=row["rom_key"])
            with obj["Body"] as stream:
                content=stream.read(3 * 1024 * 1024 + 1)
        except ClientError:
            raise HTTPException(502,"Falha na transferência da ROM pelo Cloudflare R2")
        if not content or len(content) > 3 * 1024 * 1024:
            raise HTTPException(502,"ROM inválida ou excede o limite permitido")
        return Response(content=content,media_type="application/octet-stream",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
    def save_key(user,game_id,slot):
        if not 1<=slot<=3: raise HTTPException(400,"Slot inválido")
        return f"retro/saves/{user.id}/{game_id}/{slot}.state"
    @router.put("/{game_id}/saves/{slot}")
    def save(game_id:str,slot:int,payload:SaveIn,user=Depends(current_user),db=Depends(get_db)):
        game(db,game_id)
        key=save_key(user,game_id,slot)
        try: data=base64.b64decode(payload.content,validate=True)
        except (ValueError,binascii.Error): raise HTTPException(400,"Arquivo inválido")
        if not data or len(data)>2*1024*1024: raise HTTPException(413,"Limite de 2 MiB")
        r2_client().put_object(Bucket=bucket(),Key=key,Body=data,ContentType="application/octet-stream")
        return {"saved":True}
    @router.get("/{game_id}/saves/{slot}")
    def load(game_id:str,slot:int,user=Depends(current_user),db=Depends(get_db)):
        game(db,game_id)
        key=save_key(user,game_id,slot)
        try:
            obj=r2_client().get_object(Bucket=bucket(),Key=key)
            with obj["Body"] as stream: data=stream.read(2*1024*1024+1)
        except ClientError as exc:
            if exc.response.get("Error",{}).get("Code") in ("NoSuchKey","404"): raise HTTPException(404,"Slot vazio")
            raise HTTPException(502,"Falha no armazenamento")
        if len(data)>2*1024*1024: raise HTTPException(413,"Arquivo muito grande")
        return {"content":base64.b64encode(data).decode("ascii")}
    return router
