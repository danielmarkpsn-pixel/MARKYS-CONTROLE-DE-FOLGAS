import chess
from . import play_checkers
import json
from datetime import datetime, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from .database import get_db
from .models import User

class Challenge(BaseModel):
    game: Literal["chess", "checkers"]
    opponent: int | None = Field(default=None, gt=0)

class Move(BaseModel):
    uci: str = Field(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")
    version: int = Field(ge=0)

class DraughtsMove(BaseModel):
    origin: int = Field(ge=0,le=63)
    path: list[tuple[int,int]] = Field(min_length=1,max_length=12)
    version: int = Field(ge=0)

def build_router(current_user, employee_scope):
    router = APIRouter(prefix="/api/play/arena")
    def scope(db, request, user):
        return employee_scope(db, request, user)
    def execute(db, sql, **params):
        return db.execute(text(sql), params)
    @router.get("")
    def lobby(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
        unit = scope(db, request, user)
        now = datetime.utcnow()
        execute(db, "INSERT INTO play_presence (user_id, unit_id, seen_at) VALUES (:u,:unit,:now) ON CONFLICT (user_id) DO UPDATE SET unit_id=excluded.unit_id, seen_at=excluded.seen_at", u=user.id, unit=unit, now=now)
        players = execute(db, "SELECT p.user_id FROM play_presence p JOIN users u ON u.id=p.user_id WHERE p.unit_id=:unit AND p.seen_at>=:cutoff AND p.user_id<>:u AND u.active=true ORDER BY p.user_id LIMIT 100", unit=unit, cutoff=now-timedelta(seconds=45), u=user.id).mappings().all()
        rows = execute(db, "SELECT id, game, creator_id, opponent_id, status, expires_at, match_result FROM play_duels WHERE unit_id=:unit AND ((status='waiting' AND expires_at>:now AND (opponent_id IS NULL OR opponent_id=:u OR creator_id=:u)) OR ((creator_id=:u OR opponent_id=:u))) ORDER BY id DESC LIMIT 100", unit=unit, now=now, u=user.id).mappings().all()
        db.commit()
        return {"me":user.id,"players":[dict(p) for p in players],"duels":[dict(x) for x in rows]}
    @router.post("")
    def create(payload: Challenge, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
        unit = scope(db, request, user)
        now = datetime.utcnow()
        if payload.opponent is not None:
            valid = execute(db, "SELECT p.user_id FROM play_presence p JOIN users u ON u.id=p.user_id WHERE p.user_id=:o AND p.unit_id=:unit AND p.seen_at>=:cutoff AND u.active=true", o=payload.opponent, unit=unit, cutoff=now-timedelta(seconds=45)).first()
            if not valid or payload.opponent==user.id:
                raise HTTPException(400,"Adversário indisponível")
        execute(db, "SELECT id FROM users WHERE id=:u FOR UPDATE", u=user.id)
        if execute(db, "SELECT id FROM play_duels WHERE creator_id=:u AND unit_id=:unit AND status='waiting' AND expires_at>:now", u=user.id, unit=unit, now=now).first():
            raise HTTPException(409,"Já existe um desafio aguardando")
        row=execute(db, "INSERT INTO play_duels (unit_id,game,creator_id,opponent_id,status,expires_at) VALUES (:unit,:game,:u,:o,'waiting',:expiry) RETURNING id", unit=unit,game=payload.game,u=user.id,o=payload.opponent,expiry=now+timedelta(minutes=10)).first()
        db.commit()
        return {"id":row[0]}
    @router.post("/{duel_id}/accept")
    def accept(duel_id:int, request:Request, user:User=Depends(current_user), db:Session=Depends(get_db)):
        unit=scope(db,request,user)
        row=execute(db,"UPDATE play_duels SET status='accepted', opponent_id=:u WHERE id=:id AND unit_id=:unit AND status='waiting' AND expires_at>:now AND creator_id<>:u AND (opponent_id IS NULL OR opponent_id=:u) RETURNING id",u=user.id,id=duel_id,unit=unit,now=datetime.utcnow()).first()
        if not row: raise HTTPException(409,"Desafio indisponível")
        db.commit()
        return {"id":row[0]}
    @router.post("/{duel_id}/cancel")
    def cancel(duel_id:int, request:Request, user:User=Depends(current_user), db:Session=Depends(get_db)):
        unit=scope(db,request,user)
        row=execute(db,"UPDATE play_duels SET status='cancelled' WHERE id=:id AND unit_id=:unit AND ((status='waiting' AND creator_id=:u) OR (status='accepted' AND (creator_id=:u OR opponent_id=:u))) RETURNING id",id=duel_id,unit=unit,u=user.id).first()
        if not row: raise HTTPException(409,"Desafio indisponível")
        db.commit()
        return {"id":row[0]}
    def match(db, request, user, duel_id, lock=False):
        unit=scope(db,request,user)
        row=execute(db,"SELECT * FROM play_duels WHERE id=:id AND unit_id=:unit AND game='chess' AND status='accepted' AND (creator_id=:u OR opponent_id=:u)"+(" FOR UPDATE" if lock else ""),id=duel_id,unit=unit,u=user.id).mappings().first()
        if not row: raise HTTPException(404,"Partida indisponível")
        board=chess.Board()
        for move in json.loads(row["moves_json"]):
            board.push_uci(move)
        return row,board
    def state(row,board,user):
        outcome=board.outcome(claim_draw=False)
        return {"fen":board.fen(),"version":len(board.move_stack),"color":"w" if row["creator_id"]==user.id else "b","turn":"w" if board.turn else "b","legal":[m.uci() for m in board.legal_moves] if not outcome else [],"result":outcome.result() if outcome else row["match_result"],"history":[m.uci() for m in board.move_stack]}
    @router.get("/{duel_id}/chess")
    def chess_state(duel_id:int,request:Request,user:User=Depends(current_user),db:Session=Depends(get_db)):
        row,board=match(db,request,user,duel_id)
        return state(row,board,user)
    @router.post("/{duel_id}/chess")
    def chess_move(duel_id:int,payload:Move,request:Request,user:User=Depends(current_user),db:Session=Depends(get_db)):
        row,board=match(db,request,user,duel_id,True)
        if row["match_result"] or board.is_game_over() or len(board.move_stack)!=payload.version or board.turn!=(row["creator_id"]==user.id):
            raise HTTPException(409,"Partida atualizada ou turno inválido")
        move=chess.Move.from_uci(payload.uci)
        if move not in board.legal_moves: raise HTTPException(400,"Jogada inválida")
        board.push(move)
        result=board.outcome(claim_draw=False)
        value=result.result() if result else None
        execute(db,"UPDATE play_duels SET moves_json=:moves,match_result=:result WHERE id=:id",moves=json.dumps([m.uci() for m in board.move_stack]),result=value,id=duel_id)
        db.commit()
        return state(dict(row,match_result=value),board,user)
    def draughts_state(row,user):
        history=json.loads(row["moves_json"])
        board,turn=play_checkers.replay(history)
        moves=play_checkers.legal(board,turn)
        result=row["match_result"] or (("0-1" if turn==1 else "1-0") if not moves else None)
        return {"board":board,"turn":turn,"color":1 if row["creator_id"]==user.id else -1,"version":len(history),"legal":moves if not result else [],"result":result}
    def draughts_row(db,request,user,duel_id,lock=False):
        unit=scope(db,request,user)
        row=execute(db,"SELECT * FROM play_duels WHERE id=:id AND unit_id=:unit AND game='checkers' AND status='accepted' AND (creator_id=:u OR opponent_id=:u)"+(" FOR UPDATE" if lock else ""),id=duel_id,unit=unit,u=user.id).mappings().first()
        if not row: raise HTTPException(404,"Partida indisponível")
        return row
    @router.get("/{duel_id}/checkers")
    def checkers_state(duel_id:int,request:Request,user:User=Depends(current_user),db:Session=Depends(get_db)):
        return draughts_state(draughts_row(db,request,user,duel_id),user)
    @router.post("/{duel_id}/checkers")
    def checkers_move(duel_id:int,payload:DraughtsMove,request:Request,user:User=Depends(current_user),db:Session=Depends(get_db)):
        row=draughts_row(db,request,user,duel_id,True)
        state=draughts_state(row,user)
        if state["result"] or state["turn"]!=state["color"] or state["version"]!=payload.version:
            raise HTTPException(409,"Turno inválido ou partida atualizada")
        move=(payload.origin,[tuple(x) for x in payload.path])
        if move not in state["legal"]: raise HTTPException(400,"Jogada inválida")
        history=json.loads(row["moves_json"])
        history.append(move)
        board,turn=play_checkers.replay(history)
        result=None if play_checkers.legal(board,turn) else ("0-1" if turn==1 else "1-0")
        updated=dict(row,moves_json=json.dumps(history),match_result=result)
        execute(db,"UPDATE play_duels SET moves_json=:moves,match_result=:result WHERE id=:id",moves=updated["moves_json"],result=result,id=duel_id)
        db.commit()
        return draughts_state(updated,user)
    return router
