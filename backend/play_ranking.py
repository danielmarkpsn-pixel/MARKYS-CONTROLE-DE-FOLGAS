from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from .database import get_db
from .models import User

class Score(BaseModel):
    game: Literal["memory","snake","quiz"]
    level: int = Field(ge=0,le=4)
    points: int = Field(ge=0,le=12000)
    round_id: UUID

def build_router(current_user, employee_scope):
    router=APIRouter(prefix="/api/play/ranking")
    @router.post("")
    def save(payload:Score,request:Request,user:User=Depends(current_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        limits={"memory":[600,800,1200,1800,2400],"snake":[12000]*4,"quiz":[2000]}
        caps=limits[payload.game]
        if payload.level>=len(caps) or payload.points>caps[payload.level]:
            raise HTTPException(400,"Pontuação inválida")
        db.execute(text("INSERT INTO play_scores (unit_id,user_id,game,level,points,round_id,created_at) VALUES (:unit,:u,:game,:level,:points,:round,:now) ON CONFLICT (user_id,round_id) DO NOTHING"),{"unit":unit,"u":user.id,"game":payload.game,"level":payload.level,"points":payload.points,"round":str(payload.round_id),"now":datetime.utcnow()})
        db.commit()
        return {"saved":True,"verified":False}
    @router.get("")
    def ranking(request:Request,game:Literal["memory","snake","quiz"]="memory",level:int=0,period:Literal["week","month","all"]="all",user:User=Depends(current_user),db:Session=Depends(get_db)):
        unit=employee_scope(db,request,user)
        now=datetime.utcnow()
        cutoff=now-timedelta(days=7 if period=="week" else 30) if period!="all" else datetime(1970,1,1)
        params={"unit":unit,"game":game,"level":level,"cutoff":cutoff,"u":user.id}
        rows=db.execute(text("SELECT s.user_id,MAX(s.points) AS points,COUNT(*) AS rounds FROM play_scores s JOIN users u ON u.id=s.user_id WHERE s.unit_id=:unit AND s.game=:game AND s.level=:level AND s.created_at>=:cutoff AND u.active=true GROUP BY s.user_id ORDER BY points DESC,s.user_id LIMIT 50"),params).mappings().all()
        personal=db.execute(text("SELECT game,level,MAX(points) AS record,COUNT(*) AS rounds FROM play_scores WHERE unit_id=:unit AND user_id=:u GROUP BY game,level ORDER BY game,level"),params).mappings().all()
        matches=db.execute(text("SELECT game,COUNT(*) AS played,SUM(CASE WHEN match_result='1/2-1/2' THEN 1 ELSE 0 END) AS draws,SUM(CASE WHEN (creator_id=:u AND match_result='1-0') OR (opponent_id=:u AND match_result='0-1') THEN 1 ELSE 0 END) AS wins FROM play_duels WHERE unit_id=:unit AND (creator_id=:u OR opponent_id=:u) AND match_result IN ('1-0','0-1','1/2-1/2') GROUP BY game"),params).mappings().all()
        return {"me":user.id,"ranking":[dict(x) for x in rows],"personal":[dict(x) for x in personal],"matches":[dict(x,losses=x["played"]-x["wins"]-x["draws"]) for x in matches],"verified":False}
    return router
