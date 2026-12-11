from dotenv import load_dotenv
load_dotenv()
import csv, hashlib, hmac, io, os, secrets, re, base64, struct, time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Request
from openpyxl import Workbook, load_workbook
from zipfile import ZipFile
from pydantic import ValidationError
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from .database import Base, engine, get_db, DATA_DIR
from .models import Employee, LeaveType, LeaveGrant, LeaveHistory, LeaveLimit, User, AuditLog, LoginAttempt, Cbo, Unit, Council, State, Municipality, Agency, Contract, Sector, Team
from .schema_upgrade import upgrade_legacy_schema

APP_ENV = os.getenv("APP_ENV", "development").lower()
CONFIGURED_APP_SECRET_KEY = os.getenv("APP_SECRET_KEY")
APP_SECRET_KEY = CONFIGURED_APP_SECRET_KEY or secrets.token_urlsafe(32)
if APP_ENV == "production":
    if len(os.getenv("MARKYS_UNIT_NAME", "").strip()) < 2:
        raise RuntimeError("Configure MARKYS_UNIT_NAME com o nome da unidade.")
    if not CONFIGURED_APP_SECRET_KEY or len(CONFIGURED_APP_SECRET_KEY) < 32 or CONFIGURED_APP_SECRET_KEY.startswith("SUBSTITUA_"):
        raise RuntimeError("Defina APP_SECRET_KEY persistente com pelo menos 32 caracteres aleatórios.")
    if not os.getenv("DATABASE_URL", "").startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Em produção, configure PostgreSQL em DATABASE_URL.")
    if os.getenv("COOKIE_HTTPS_ONLY", "false").lower() != "true":
        raise RuntimeError("Em produção, COOKIE_HTTPS_ONLY=true é obrigatório.")

# Vercel uses a pre-migrated database; never run DDL on cold starts.
if not os.getenv("VERCEL"):
    Base.metadata.create_all(bind=engine)
    upgrade_legacy_schema(engine)
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS security_sessions (
            id VARCHAR(64) PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            proof VARCHAR(64) NOT NULL,
            started_at BIGINT NOT NULL,
            last_seen BIGINT NOT NULL
        )"""))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_security_sessions_user ON security_sessions(user_id)"))
        conn.execute(text("CREATE TABLE IF NOT EXISTS admin_totp_state (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, last_counter BIGINT NOT NULL DEFAULT -1)"))
if engine.dialect.name != "postgresql":
    raise RuntimeError("A branch multiunidades exige PostgreSQL de homologação.")
with engine.connect() as conn:
    if not conn.execute(text("SELECT to_regclass('multiunit_migration')")).scalar():
        raise RuntimeError("Execute a migração multiunidades aprovada antes de iniciar.")
    if not conn.execute(text("SELECT count(*) FROM multiunit_migration WHERE id=1")).scalar():
        raise RuntimeError("Migração multiunidades não inicializada.")
    if conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='employees' AND column_name='access_unit_id' AND is_nullable='NO'")).scalar() != 1:
        raise RuntimeError("Migração multiunidades incompleta.")
app = FastAPI(title="MARKYS — Controle de Folgas", version="0.4.0",
              description="Aplicação independente baseada nas regras identificadas no projeto de exemplo.")
app.add_middleware(SessionMiddleware, secret_key=APP_SECRET_KEY,
                   max_age=28800, same_site="lax", https_only=os.getenv("COOKIE_HTTPS_ONLY", "false").lower() == "true")
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = None
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        public_origin = os.getenv("APP_PUBLIC_ORIGIN", "").strip().rstrip("/") or os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/") or str(request.base_url).rstrip("/")
        if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin != public_origin):
            response = JSONResponse({"detail": "Origem da solicitação não autorizada."}, status_code=403)
    if response is None:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if request.url.path == "/static/retro-player.html" else "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if APP_ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

ROOT = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


def uppercase_text_fields(values: dict, exclude: set[str] | None = None) -> dict:
    excluded = exclude or set()
    for key, value in list(values.items()):
        if key not in excluded and isinstance(value, str):
            values[key] = value.upper()
    return values

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + salt.hex() + "$" + digest.hex()

def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$", 2)
        if scheme != "scrypt": return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def audit(db: Session, request: Request, action: str, entity: str, entity_id: int | None = None, detail: str | None = None):
    db.add(AuditLog(username=request.session.get("username", "sistema"), action=action,
                    entity=entity, entity_id=entity_id, detail=detail))

@app.on_event("startup")
def seed_default_leave_types():
    # Defaults are initialized per unit by the migration and unit creation.
    return
    defaults = [
        ("Ação", "Folga por participação em ação", 45),
        ("TRE", "Folga relacionada ao TRE", 1825),
        ("Campanha", "Folga por campanha", 45),
        ("Natalícia", "Folga natalícia", 365),
        ("Doação de Sangue", "Folga por doação de sangue", 45),
    ]
    from sqlalchemy.orm import Session as DbSession
    with DbSession(engine) as db:
        for name, description, validity in defaults:
            existing_type = db.scalar(select(LeaveType).where(LeaveType.name == name))
            if existing_type is None:
                db.add(LeaveType(name=name, description=description, days_validity=validity, active=True))
            else:
                # Mantém os prazos oficiais atualizados também em instalações existentes.
                existing_type.description = description
                existing_type.days_validity = validity
                existing_type.active = True
        discontinued_bank_type = db.scalar(select(LeaveType).where(LeaveType.name == "Banco de Horas"))
        if discontinued_bank_type is not None:
            discontinued_bank_type.active = False
        db.commit()

@app.on_event("startup")
def reject_default_admin_password_in_production():
    if APP_ENV != "production":
        return
    db_generator = get_db()
    db = next(db_generator)
    try:
        existing = db.scalar(select(User).where(User.username == "admin"))
        if existing and verify_password("admin", existing.password_hash):
            raise RuntimeError("A conta admin ainda usa a senha padrao. Entre localmente, altere a senha do administrador e tente novamente.")
    finally:
        db.close()
        db_generator.close()


@app.on_event("startup")
def seed_admin():
    # Em instalação local limpa, sempre disponibiliza o acesso inicial admin/admin.
    # Em produção, nunca cria credenciais padrão: a configuração precisa ser explícita.
    username = (os.getenv("ADMIN_USERNAME") or ("admin" if APP_ENV != "production" else "")).strip()
    password = os.getenv("ADMIN_PASSWORD") or ("admin" if APP_ENV != "production" else "")
    if not username or not password or password.startswith("SUBSTITUA_") or len(password) < 5:
        if APP_ENV == "production":
            raise RuntimeError("Configure as credenciais do administrador principal.")
        return
    # Nunca cria a conta com credencial padrão em modo de rede/produção.
    if APP_ENV == "production" and username.lower() == "admin" and password.lower() == "admin":
        return
    db_generator = get_db()
    db = next(db_generator)
    try:
        existing = db.scalar(select(User).where(User.username == username))
        if existing is None:
            # Garante a conta administrativa padrão mesmo se já houver contas de consulta.
            db.add(User(username=username, password_hash=hash_password(password), role="admin", active=True))
            db.commit()
        elif username.lower() == "admin" and APP_ENV != "production" and not os.getenv("ADMIN_PASSWORD"):
            # No modo local padrão, garante ADMIN/ADMIN conforme solicitado.
            existing.password_hash = hash_password("admin")
            existing.role = "admin"
            existing.active = True
            db.commit()
        if APP_ENV == "production":
            owner = db.scalar(select(User).where(User.username == username))
            if owner is None or owner.role != "admin" or not owner.active:
                raise RuntimeError("A conta administrativa principal precisa estar ativa.")
            for account in db.scalars(select(User).where(User.username != username)).all():
                if account.role in ("consulta", "admin"):
                    account.role = "usuario"
            db.commit()
    finally:
        db.close()
        db_generator.close()

def session_proof(user):
    factor = os.getenv("ADMIN_TOTP_SECRET", "").strip().upper() if user.role == "admin" else ""
    return hmac.new(APP_SECRET_KEY.encode(), (str(user.id)+":"+user.password_hash+":"+user.role+":"+factor).encode(), hashlib.sha256).hexdigest()

def authenticated_account(request, db):
    if request.session.get("play_only"):
        return None
    username = session_username(request)
    user = db.scalar(select(User).where(User.username == username, User.active.is_(True))) if username else None
    if not user or not hmac.compare_digest(request.session.get("account_proof", ""), session_proof(user)):
        request.session.clear()
        return None
    sid = request.session.get("sid", "")
    now = int(datetime.now().timestamp())
    result = db.execute(text("""UPDATE security_sessions SET last_seen=:now
        WHERE id=:sid AND user_id=:uid AND proof=:proof
        AND started_at>:absolute AND last_seen>:idle RETURNING id"""),
        {"now":now,"sid":sid,"uid":user.id,"proof":session_proof(user),"absolute":now-28800,"idle":now-1800}).scalar_one_or_none()
    db.commit()
    if not result:
        request.session.clear()
        return None
    return user

def session_username(request: Request):
    username = request.session.get("username")
    now = int(datetime.now().timestamp())
    started = request.session.get("started_at", 0)
    last = request.session.get("last_seen", 0)
    if not username or now - started >= 28800 or now - last >= 1800:
        request.session.clear()
        return None
    request.session["last_seen"] = now
    return username

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = authenticated_account(request, db)
    if not user:
        request.session.clear()
        raise HTTPException(401, "Sessão inválida. Entre novamente.")
    return user

def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin" or (APP_ENV == "production" and user.username != os.getenv("ADMIN_USERNAME", "").strip()):
        raise HTTPException(403, "Esta operação exige perfil administrador.")
    return user

def operational_user(user: User = Depends(current_user)) -> User:
    if user.role not in ("admin", "usuario"):
        raise HTTPException(403, "Acesso operacional não autorizado.")
    return user

class LoginIn(BaseModel):
    otp: str = Field(default="", max_length=6)
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)
class RegistrationIn(BaseModel):
    cpf: str = Field(min_length=11, max_length=14)
    password: str = Field(min_length=8, max_length=256)
    confirm_password: str = Field(min_length=8, max_length=256)
class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)
    confirm_password: str = Field(min_length=8, max_length=256)
class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(admin|usuario)$")
class EmployeeIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    registration: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=100)
    birth_date: date | None = None
    sex: str | None = Field(default=None, max_length=1)
    father: str | None = Field(default=None, max_length=160)
    mother: str | None = Field(default=None, max_length=160)
    ddd: str | None = Field(default=None, max_length=2)
    phone: str | None = Field(default=None, max_length=20)
    marital_status: str | None = Field(default=None, max_length=20)
    nationality: str | None = Field(default=None, max_length=100)
    naturality_code: str | None = Field(default=None, max_length=6)
    cns: str | None = Field(default=None, max_length=15)
    cbo_code: str | None = Field(default=None, max_length=6)
    council_sigla: str | None = Field(default=None, max_length=10)
    class_registration: str | None = Field(default=None, max_length=15)
    registration_uf: str | None = Field(default=None, max_length=2)
    unit_cnes: str | None = Field(default=None, max_length=7)
    team_ine: str | None = Field(default=None, max_length=10)
    contract_id: int | None = None
    appointment_date: date | None = None
    possession_date: date | None = None
    entry_date: date | None = None
    exit_date: date | None = None
    exit_reason: str | None = Field(default=None, max_length=200)
    sector_id: int | None = None
    shift: str | None = Field(default=None, max_length=10)
    weekly_hours: str | None = Field(default=None, max_length=2)
    zip_code: str | None = Field(default=None, max_length=9)
    street: str | None = Field(default=None, max_length=200)
    street_number: str | None = Field(default=None, max_length=7)
    complement: str | None = Field(default=None, max_length=100)
    neighborhood: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=255)
    cpf: str | None = Field(default=None, max_length=14)
    nis: str | None = Field(default=None, max_length=11)
    rg: str | None = Field(default=None, max_length=10)
    rg_issuer: str | None = Field(default=None, max_length=10)
    rg_uf: str | None = Field(default=None, max_length=2)
    rg_issue_date: date | None = None
    ctps: str | None = Field(default=None, max_length=8)
    ctps_series: str | None = Field(default=None, max_length=5)
    ctps_issue_date: date | None = None
    voter_title: str | None = Field(default=None, max_length=12)
    voter_zone: str | None = Field(default=None, max_length=6)
    voter_section: str | None = Field(default=None, max_length=6)
    image_path: str | None = Field(default=None, max_length=255)

class UserUpdateIn(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|usuario)$")
    active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)

class LeaveTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = None
    days_validity: int = Field(ge=1, le=3650)
class GrantIn(BaseModel):
    employee_id: int
    leave_type_id: int
    description: str | None = None
    event_date: date
    quantity: Decimal = Field(gt=0, multiple_of=1, max_digits=7, decimal_places=2)
class UseIn(BaseModel):
    grant_id: int
    requested_at: date | None = None
    leave_date: date
    quantity: Decimal = Field(gt=0, max_digits=7, decimal_places=2)
    shift: str = Field(min_length=1, max_length=10)
class BatchUseIn(BaseModel):
    grant_id: int
    requested_at: date | None = None
    leave_dates: list[date] = Field(min_length=1,max_length=31)
    quantity: Decimal
    shift: str = Field(min_length=1,max_length=10)

class LimitIn(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    daily_limit: int | None = Field(default=None, ge=0, le=10000)
@app.get("/")
def home():
    return FileResponse(ROOT / "frontend" / "index.html")

@app.get("/api/health")
def health():
    return {"status":"ok", "application":"MARKYS Controle de Folgas", "version":"0.4.0"}

@app.get("/api/unit")
def get_unit(request: Request, db: Session = Depends(get_db)):
    if APP_ENV == "production":
        user = authenticated_account(request, db)
        if not user:
            return {"configured": True, "name": "MARKYS"}
        from .multiunit_scope import resolve_unit
        try:
            unit = resolve_unit(db, request, user, os.getenv("ADMIN_USERNAME", "").strip())
        except HTTPException as exc:
            if exc.status_code == 409 and user.role == "admin":
                return {"configured": True, "name": "Selecione uma unidade", "id": None}
            raise
        return {"configured": True, **unit}
    config_path = DATA_DIR / "unit.json"
    if not config_path.exists():
        return {"configured": False, "name": None}
    try:
        import json
        data = json.loads(config_path.read_text(encoding="utf-8"))
        name = str(data.get("name", "")).strip()
        return {"configured": bool(name), "name": name or None}
    except (OSError, ValueError, TypeError):
        return {"configured": False, "name": None}

class UnitSetupIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)

@app.post("/api/unit")
def save_unit(payload: UnitSetupIn):
    if APP_ENV == "production":
        raise HTTPException(403, "A unidade online é configurada pelo administrador do servidor.")
    import json
    import re
    config_path = DATA_DIR / "unit.json"
    if config_path.exists():
        raise HTTPException(409, "A unidade já foi identificada neste computador.")
    name = re.sub(r"\s+", " ", payload.name)
    if len(name) < 2:
        raise HTTPException(422, "Informe um nome de unidade válido.")
    temporary = config_path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"name": name}, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(config_path)
    return {"configured": True, "name": name}


@app.get("/api/auth/status")
def auth_status(request: Request, db: Session = Depends(get_db)):
    if play_session(request):
        return {"authenticated": True, "username": "jogador", "role": "play", "setup_required": False}
    user = authenticated_account(request, db)
    return {"authenticated": bool(user), "username": user.username if user else None,
            "role": user.role if user else None, "setup_required": db.scalar(select(func.count()).select_from(User)) == 0}

def normalize_cpf(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) != 11 or len(set(digits)) == 1:
        raise HTTPException(422, "Informe um CPF válido com 11 dígitos.")
    for length in (9, 10):
        total = sum(int(digits[i]) * (length + 1 - i) for i in range(length))
        digit = (total * 10) % 11
        if digit == 10: digit = 0
        if digit != int(digits[length]):
            raise HTTPException(422, "Informe um CPF válido.")
    return digits

@app.post("/api/auth/register", status_code=201)
def register(payload: RegistrationIn, request: Request, db: Session = Depends(get_db)):
    if APP_ENV == "production":
        raise HTTPException(403, "Solicite seu acesso ao administrador.")
    cpf = normalize_cpf(payload.cpf)
    if payload.password != payload.confirm_password:
        raise HTTPException(422, "As senhas não conferem.")
    if db.scalar(select(User).where(User.username == cpf)):
        raise HTTPException(409, "Já existe uma conta cadastrada com este CPF.")
    item = User(username=cpf, password_hash=hash_password(payload.password), role="usuario", active=True)
    try:
        db.add(item); db.flush(); audit(db, request, "REGISTER", "user", item.id, "cadastro público com perfil consulta"); db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Já existe uma conta cadastrada com este CPF.")
    return {"ok": True, "username": item.username, "role": item.role}

@app.post("/api/auth/change-password")
def change_password(payload: ChangePasswordIn, request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "A senha atual está incorreta.")
    if payload.new_password != payload.confirm_password:
        raise HTTPException(422, "A confirmação da nova senha não confere.")
    user.password_hash = hash_password(payload.new_password)
    request.session["account_proof"] = session_proof(user)
    db.execute(text("DELETE FROM security_sessions WHERE user_id=:uid AND id<>:sid"), {"uid":user.id,"sid":request.session.get("sid","")})
    db.execute(text("UPDATE security_sessions SET proof=:proof WHERE id=:sid AND user_id=:uid"), {"proof":session_proof(user),"sid":request.session.get("sid",""),"uid":user.id})
    audit(db, request, "CHANGE_PASSWORD", "user", user.id, "administrador alterou a própria senha")
    db.commit()
    return {"ok": True}

def verify_admin_totp(db, user, code):
    secret = os.getenv("ADMIN_TOTP_SECRET", "").strip().upper()
    if not secret:
        return True
    if not re.fullmatch(r"[0-9]{6}", code):
        return False
    try:
        key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    except Exception:
        return False
    if len(key) < 20:
        return False
    counter = int(time.time()) // 30
    for step in (counter, counter-1, counter+1):
        digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
        offset = digest[-1] & 15
        value = (struct.unpack(">I", digest[offset:offset+4])[0] & 0x7fffffff) % 1000000
        if hmac.compare_digest(code, f"{value:06d}"):
            return db.execute(text("""INSERT INTO admin_totp_state(user_id,last_counter) VALUES(:uid,:step)
                ON CONFLICT(user_id) DO UPDATE SET last_counter=EXCLUDED.last_counter
                WHERE admin_totp_state.last_counter < EXCLUDED.last_counter RETURNING user_id"""),
                {"uid":user.id,"step":step}).scalar_one_or_none() is not None
    return False

@app.post("/api/auth/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    remote = request.client.host if request.client else "unknown"
    remote_key = hmac.new(APP_SECRET_KEY.encode(), remote.encode(), hashlib.sha256).hexdigest()
    cutoff = datetime.utcnow() - timedelta(minutes=15)
    db.query(LoginAttempt).filter(LoginAttempt.attempted_at < cutoff).delete(synchronize_session=False)
    failures = db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.remote_key == remote_key, LoginAttempt.attempted_at >= cutoff)) or 0
    if failures >= 8:
        audit(db, request, "LOGIN_BLOCKED", "authentication", None, "Limite temporário de tentativas")
        db.commit()
        raise HTTPException(429, "Muitas tentativas. Aguarde 15 minutos antes de tentar novamente.")
    login_name = payload.username.strip()
    if login_name.casefold() == "jogador":
        if not hmac.compare_digest(payload.password.encode(), os.getenv("PLAY_SHARED_PASSWORD", "12345").encode()):
            db.add(LoginAttempt(remote_key=remote_key))
            db.commit()
            raise HTTPException(401, "Usuário ou senha inválidos.")
        request.session.clear()
        request.session["play_only"] = True
        request.session["play_started"] = int(time.time())
        db.commit()
        return {"username": "jogador", "role": "play"}
    if login_name == os.getenv("ADMIN_USERNAME", "").strip():
        pass
    elif login_name.lower() == "admin":
        login_name = "admin"
    else:
        login_name = "".join(ch for ch in login_name if ch.isdigit()) if any(ch.isdigit() for ch in login_name) else login_name
    user = db.scalar(select(User).where(User.username == login_name, User.active.is_(True)))
    if not user or not verify_password(payload.password, user.password_hash):
        audit(db, request, "LOGIN_FAILED", "authentication", None, "Credenciais inválidas")
        db.add(LoginAttempt(remote_key=remote_key))
        db.commit()
        raise HTTPException(401, "Usuário ou senha inválidos.")
    if user.role == "admin" and not verify_admin_totp(db, user, payload.otp):
        db.add(LoginAttempt(remote_key=remote_key))
        audit(db, request, "LOGIN_FAILED", "authentication", None, "Segundo fator inválido")
        db.commit()
        raise HTTPException(401, "Código de autenticação inválido ou ausente.")
    db.query(LoginAttempt).filter(LoginAttempt.remote_key == remote_key).delete(synchronize_session=False)
    request.session.clear()
    request.session["username"] = user.username
    request.session["account_proof"] = session_proof(user)
    request.session["started_at"] = request.session["last_seen"] = int(datetime.now().timestamp())
    if user.role == "admin":
        default_unit=db.execute(text("SELECT a.id FROM multiunit_migration m JOIN access_units a ON a.id=m.initial_unit_id WHERE m.id=1 AND a.active=TRUE")).scalar_one_or_none()
        if default_unit is not None: request.session["selected_unit_id"]=default_unit
    else:
        from .multiunit_scope import resolve_unit
        try:
            resolve_unit(db, request, user, os.getenv("ADMIN_USERNAME", "").strip())
        except HTTPException:
            request.session.clear()
            raise
    now = int(datetime.now().timestamp())
    sid = secrets.token_hex(32)
    request.session["sid"] = sid
    db.execute(text("DELETE FROM security_sessions WHERE started_at<=:absolute OR last_seen<=:idle"), {"absolute":now-28800,"idle":now-1800})
    db.execute(text("INSERT INTO security_sessions(id,user_id,proof,started_at,last_seen) VALUES(:sid,:uid,:proof,:now,:now)"), {"sid":sid,"uid":user.id,"proof":session_proof(user),"now":now})
    audit(db, request, "LOGIN", "user", user.id)
    db.commit()
    return {"username": user.username, "role": user.role}

@app.post("/api/auth/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    db.execute(text("DELETE FROM security_sessions WHERE id=:sid"), {"sid":request.session.get("sid","")})
    db.commit()
    request.session.clear()
    return {"ok": True}

@app.get("/api/admin/security/events")
def security_events(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.action.in_(["LOGIN","LOGIN_FAILED","LOGIN_BLOCKED","REVOKE_SESSION","CHANGE_PASSWORD"])).order_by(AuditLog.id.desc()).limit(100)).all()
    return [{"id":r.id,"username":r.username,"action":r.action,"detail":r.detail,"created_at":r.created_at.isoformat()+"Z"} for r in rows]

@app.get("/api/admin/security/sessions")
def list_security_sessions(request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = int(datetime.now().timestamp())
    rows = db.execute(text("""SELECT s.id,s.user_id,u.username,s.started_at,s.last_seen
        FROM security_sessions s JOIN users u ON u.id=s.user_id
        WHERE u.active AND s.started_at>:absolute AND s.last_seen>:idle ORDER BY s.last_seen DESC"""),
        {"absolute":now-28800,"idle":now-1800}).mappings()
    return [{"id":r["id"],"user_id":r["user_id"],"username":r["username"],"started_at":r["started_at"],"last_seen":r["last_seen"],"current":r["id"]==request.session.get("sid")} for r in rows]

@app.delete("/api/admin/security/sessions/{session_id}")
def revoke_security_session(session_id: str, request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    if session_id == request.session.get("sid"):
        raise HTTPException(422, "Use Sair para encerrar a sessão atual.")
    target = db.execute(text("DELETE FROM security_sessions WHERE id=:sid RETURNING user_id"), {"sid":session_id}).scalar_one_or_none()
    if target is None:
        raise HTTPException(404, "Sessão não encontrada.")
    audit(db, request, "REVOKE_SESSION", "user", target)
    db.commit()
    return {"ok":True}

@app.get("/api/users")
def list_users(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [{"id":x.id,"username":x.username,"role":x.role,"active":x.active,"access_unit_id":x.access_unit_id,"created_at":x.created_at.isoformat()}
            for x in db.scalars(select(User).order_by(User.username)).all()]

@app.post("/api/users", status_code=201)
def create_user(payload: UserIn, request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    raise HTTPException(410, "Use o cadastro de CPF e unidade.")
    if payload.role != "usuario":
        raise HTTPException(403, "Somente o administrador principal pode ter perfil administrativo.")
    username = payload.username.strip()
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(409, "Este usuário já existe.")
    item = User(username=username, password_hash=hash_password(payload.password), role=payload.role, active=True)
    try:
        db.add(item); db.flush(); audit(db, request, "CREATE", "user", item.id, payload.role); db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Este usuário já existe.")
    return {"id":item.id,"username":item.username,"role":item.role,"active":item.active}

@app.patch("/api/users/{user_id}")
def update_user(user_id: int, payload: UserUpdateIn, request: Request,
                user: User = Depends(admin_user), db: Session = Depends(get_db)):
    item = db.get(User, user_id)
    if not item: raise HTTPException(404, "Usuário não encontrado.")
    if item.id == user.id and payload.active is False:
        raise HTTPException(422, "Não é permitido desativar a própria conta.")
    if item.id == user.id and payload.role is not None and payload.role != "admin":
        raise HTTPException(422, "Não é permitido rebaixar a própria conta administrativa.")
    removing_admin = item.role == "admin" and ((payload.active is False) or (payload.role == "usuario"))
    if removing_admin:
        active_admins = db.scalar(select(func.count()).select_from(User).where(User.active.is_(True), User.role == "admin")) or 0
        if active_admins <= 1:
            raise HTTPException(422, "Não é permitido remover ou rebaixar o último administrador ativo.")
    if payload.role == "admin" and item.id != user.id:
        raise HTTPException(403, "Não é permitido criar outro administrador.")
    if payload.role is not None: item.role = payload.role
    if payload.active is not None: item.active = payload.active
    if payload.password: item.password_hash = hash_password(payload.password)
    if payload.password or payload.active is False:
        db.execute(text("DELETE FROM security_sessions WHERE user_id=:uid"), {"uid":item.id})
    audit(db, request, "UPDATE", "user", item.id, "perfil/estado/senha atualizados")
    db.commit()
    return {"id":item.id,"username":item.username,"role":item.role,"active":item.active}

@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    item = db.get(User, user_id)
    if not item:
        raise HTTPException(404, "Usuário não encontrado.")
    if item.id == user.id:
        raise HTTPException(422, "Não é permitido excluir o próprio usuário conectado.")
    if item.role == "admin" and item.active:
        active_admins = db.scalar(select(func.count()).select_from(User).where(User.active.is_(True), User.role == "admin")) or 0
        if active_admins <= 1:
            raise HTTPException(422, "Não é permitido excluir o último administrador ativo.")
    audit(db, request, "DELETE", "user", item.id, "usuário excluído")
    db.delete(item)
    db.commit()
    return {"ok": True}

def employee_scope(db, request, user):
    from .multiunit_scope import resolve_unit
    return resolve_unit(db, request, user, os.getenv("ADMIN_USERNAME", "").strip())["id"]

def employee_public(e: Employee):
    # Dados pessoais/documentos não são enviados na listagem geral.
    return {"id":e.id,"name":e.name,"registration":e.registration,"category":e.category,
            "birth_date":e.birth_date.isoformat() if e.birth_date else None,"weekly_hours":e.weekly_hours,
            "cbo_code":e.cbo_code,"unit_cnes":e.unit_cnes,"team_ine":e.team_ine,"shift":e.shift,
            "entry_date":e.entry_date.isoformat() if e.entry_date else None,
            "exit_date":e.exit_date.isoformat() if e.exit_date else None,
            "active":bool(e.active and e.exit_date is None)}

def employee_private(e: Employee):
    result = employee_public(e)
    for key in ("birth_date","sex","father","mother","ddd","phone","marital_status","nationality",
                "naturality_code","cns","council_sigla","class_registration","registration_uf","contract_id",
                "appointment_date","possession_date","exit_reason","sector_id","weekly_hours","zip_code",
                "street","street_number","complement","neighborhood","email","cpf","nis","rg","rg_issuer",
                "rg_uf","rg_issue_date","ctps","ctps_series","ctps_issue_date","voter_title","voter_zone",
                "voter_section","image_path"):
        value = getattr(e, key)
        result[key] = value.isoformat() if isinstance(value, date) else value
    return result

@app.get("/api/employees")
def list_employees(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    return [employee_public(e) for e in db.scalars(select(Employee).where(Employee.access_unit_id == unit_id).order_by(Employee.name)).all()]

@app.get("/api/employees/{employee_id}")
def get_employee(request: Request, employee_id: int, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    item = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.access_unit_id == unit_id))
    if not item: raise HTTPException(404, "Funcionário não encontrado.")
    return employee_private(item)

def parse_import_schedule(hours, shift):
    aliases = {"MANHÃ":"MANHÃ","MANHA":"MANHÃ","MATUTINO":"MANHÃ","TARDE":"TARDE","VESPERTINO":"TARDE","INTEGRAL":"INTEGRAL","NOITE":"NOITE","NOTURNO":"NOITE"}
    shift = str(shift or "").strip().upper()
    for value in (hours, shift):
        schedule = str(value or "").strip().upper()
        # Jornadas administrativas com carga semanal no início.
        leading = re.match(r"^(\d{1,2})\s*H\s+SEG\s*[-–]\s*SEX\b", schedule)
        if leading:
            return int(leading.group(1)), "INTEGRAL"
        if re.fullmatch(r"HORA\s+DE\s+TRABALHO\s*\(\s*0?8:00\s*[-–]\s*12:00\s+E\s+13:00\s*[-–]\s*17:00\s*\)", schedule):
            return 40, "INTEGRAL"
        match = re.search(r"\b(INTEGRAL|MANHÃ|MANHA|MATUTINO|TARDE|VESPERTINO|NOITE|NOTURNO)\s*(\d{1,2})\s*H\b", schedule)
        if match:
            return int(match.group(2)), aliases[match.group(1)]
        leading_hours = re.match(r"^(\d{1,2})\s*H\b", schedule)
        if leading_hours and int(leading_hours.group(1)) in (40, 44, 45):
            return int(leading_hours.group(1)), "INTEGRAL"
        # Expediente dividido em dois períodos, de segunda a sexta.
        clock = r"(\d{1,2}):(\d{2})(?::\d{2})?\s*H?"
        periods = re.fullmatch(r"(?:HORA\s+DE\s+TRABALHO\s*)?\(\s*" + clock + r"\s*(?:A|[-–])\s*" + clock + r"\s*(?:E|[-–])\s*" + clock + r"\s*(?:A|[-–])\s*" + clock + r"\s*\)", schedule)
        if periods:
            parts = [int(n) for n in periods.groups()]
            if all(0 <= parts[i] <= 23 and 0 <= parts[i+1] <= 59 for i in range(0,8,2)):
                start, end, restart, finish = [parts[i]*60+parts[i+1] for i in range(0,8,2)]
                if start < end <= restart < finish:
                    weekly = ((end-start)+(finish-restart))*5
                    if weekly % 60 == 0 and weekly//60 in (40,44,45):
                        return weekly//60, "INTEGRAL"
    return hours, aliases.get(shift, shift)

IMPORT_HEADERS = ("NOME", "NASCIMENTO", "CATEGORIA", "CARGA SEMANAL", "TURNO", "MATRÍCULA")

def build_employee_template():
    book = Workbook()
    sheet = book.active
    sheet.title = "Funcionários"
    sheet.append(IMPORT_HEADERS)
    sheet.freeze_panes = "A2"
    from openpyxl.comments import Comment
    sheet["D1"].comment = Comment("Informe 40 ou INTEGRAL 40H (08:00 A 12:00 - 13:00 A 17:00). Também aceita 44H SEG-SEX (...) e HORA DE TRABALHO (08:00-12:00 E 13:00-17:00). No formato completo, deixe TURNO vazio.", "MARKYS")
    for column, width in zip("ABCDEF", (42, 20, 32, 20, 20, 22)):
        sheet.column_dimensions[column].width = width
    for row in range(2, 1002):
        sheet.cell(row, 6).number_format = "@"
        sheet.cell(row, 2).number_format = "dd/mm/yyyy"
    output = io.BytesIO()
    book.save(output)
    output.seek(0)
    return output

@app.get("/api/employee-import/template")
def employee_import_template(user: User = Depends(operational_user)):
    return StreamingResponse(build_employee_template(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=funcionarios-modelo.xlsx"})

@app.post("/api/employee-import")
async def employee_import(request: Request, confirm: bool = False, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(413, "Planilha acima de 5 MB.")
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError("Arquivo muito grande")
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
    except Exception:
        raise HTTPException(422, "Selecione uma planilha XLSX válida.")
    rows, errors = [], []
    existing = db.scalars(select(Employee).where(Employee.access_unit_id == unit_id)).all()
    registrations = {str(e.registration).strip().upper() for e in existing if e.registration}
    identities = {(e.name.strip().upper(), e.birth_date) for e in existing}
    try:
        sheet = book.active
        iterator = sheet.iter_rows(values_only=True, max_col=6)
        headers = tuple(str(v or "").strip().upper() for v in next(iterator, ()))
        if headers != IMPORT_HEADERS and headers not in {("NOME","NASCIMENTO","CATEGORIA","JORNADA","MATRÍCULA",""), ("NOME","NASCIMENTO","CATEGORIA","CARGA HORÁRIA","MATRÍCULA","")}:
            raise HTTPException(422, "Use os cabeçalhos da planilha modelo.")
        for line, cells in enumerate(iterator, 2):
            if line > 10001:
                raise HTTPException(422, "Limite de 10.000 linhas por arquivo.")
            if all(v is None or v == "" for v in cells):
                continue
            try:
                if any(isinstance(v, str) and v.startswith("=") for v in cells):
                    raise ValueError("Fórmulas não são permitidas.")
                name, birth, category, hours, shift, registration = cells
                if headers != IMPORT_HEADERS:
                    registration, shift = shift, None
                name, category, shift = [str(v or "").strip().upper() for v in (name, category, shift)]
                registration = str(registration).strip().upper() if registration is not None else None
                registration = registration or None
                if isinstance(birth, datetime):
                    birth = birth.date()
                elif isinstance(birth, str):
                    birth = datetime.strptime(birth.strip(), "%d/%m/%Y").date()
                if not isinstance(birth, date) or birth > date.today():
                    raise ValueError("Data de nascimento inválida.")
                hours, shift = parse_import_schedule(hours, shift)
                if not category or shift not in {"MANHÃ", "TARDE", "NOITE", "INTEGRAL"}:
                    raise ValueError("Informe categoria e turno válido.")
                if isinstance(hours, bool) or float(hours) != int(float(hours)) or not 1 <= int(float(hours)) <= 60:
                    raise ValueError("Carga semanal deve ser inteira, de 1 a 60.")
                payload = EmployeeIn(name=name, birth_date=birth, category=category, weekly_hours=str(int(float(hours))), shift=shift, registration=registration)
                if registration and registration in registrations or (name, birth) in identities:
                    raise ValueError("Possível funcionário duplicado.")
                if registration:
                    registrations.add(registration)
                identities.add((name, birth))
                rows.append(payload)
            except (ValueError, TypeError, ValidationError, OverflowError) as exc:
                errors.append({"line": line, "message": str(exc)})
    finally:
        book.close()
    if confirm and not errors and rows:
        try:
            for payload in rows:
                item = Employee(**payload.model_dump(), active=True, access_unit_id=unit_id)
                db.add(item)
                db.flush()
                audit(db, request, "CREATE", "employee", item.id, item.name)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Conflito de cadastro. Nenhum registro importado.")
    return {"count": len(rows), "errors": errors, "created": len(rows) if confirm and not errors else 0, "preview": [p.model_dump(mode="json") for p in rows[:100]]}

@app.post("/api/employees", status_code=201)
def create_employee(payload: EmployeeIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    name = payload.name.strip()
    registration = payload.registration.strip() if payload.registration and payload.registration.strip() else None
    if not name: raise HTTPException(422, "Informe o nome do funcionário.")
    if registration and db.scalar(select(Employee).where(Employee.access_unit_id == unit_id).where(Employee.registration == registration)):
        raise HTTPException(409, "Já existe funcionário com esta matrícula.")
    values = uppercase_text_fields(payload.model_dump(), {"email"})
    name = name.upper()
    registration = registration.upper() if registration else None
    values["name"] = name
    values["registration"] = registration
    values["category"] = (payload.category or "").strip() or None
    if payload.cbo_code and not values["category"]:
        cbo = db.get(Cbo, payload.cbo_code)
        if cbo: values["category"] = cbo.category
    values["active"] = payload.exit_date is None
    values["email"] = (payload.email or "").strip().lower() or None
    values["cpf"] = (payload.cpf or "").strip() or None
    for key in ("email","cpf"):
        value = values[key]
        if value and db.scalar(select(Employee).where(Employee.access_unit_id == unit_id).where(getattr(Employee,key)==value)):
            raise HTTPException(409, f"Já existe funcionário com este {key.upper()}.")
    item = Employee(**values, access_unit_id=unit_id)
    try:
        db.add(item); db.flush(); audit(db, request, "CREATE", "employee", item.id, name); db.commit(); db.refresh(item)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Há matrícula, CPF, e-mail ou referência já cadastrada.")
    return employee_public(item)

@app.put("/api/employees/{employee_id}")
def update_employee(employee_id: int, payload: EmployeeIn, request: Request,
                    user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    item = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.access_unit_id == unit_id))
    if not item: raise HTTPException(404, "Funcionário não encontrado.")
    values = uppercase_text_fields(payload.model_dump(), {"email"})
    values["name"] = payload.name.strip().upper()
    values["registration"] = (payload.registration or "").strip().upper() or None
    values["category"] = (payload.category or "").strip().upper() or None
    values["email"] = (payload.email or "").strip().lower() or None
    values["cpf"] = (payload.cpf or "").strip() or None
    if payload.cbo_code and not values["category"]:
        cbo = db.get(Cbo, payload.cbo_code)
        if cbo: values["category"] = cbo.category
    for key in ("registration","email","cpf"):
        value = values.get(key)
        if value and db.scalar(select(Employee).where(Employee.access_unit_id == unit_id).where(getattr(Employee,key)==value, Employee.id != employee_id)):
            raise HTTPException(409, f"Já existe funcionário com este {key}.")
    values["active"] = payload.exit_date is None
    for key,value in values.items():
        setattr(item,key,value)
    try:
        audit(db, request, "UPDATE", "employee", item.id, item.name); db.commit(); db.refresh(item)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Há matrícula, CPF, e-mail ou referência já cadastrada.")
    return employee_public(item)

@app.get("/api/lookups")
def list_lookups(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {
        "cbos":[{"code":x.code,"description":x.description,"category":x.category} for x in db.scalars(select(Cbo).order_by(Cbo.description)).all()],
        "units":[{"cnes":x.cnes,"name":x.name} for x in db.scalars(select(Unit).order_by(Unit.name)).all()],
        "teams":[{"ine":x.ine,"name":x.name} for x in db.scalars(select(Team).order_by(Team.name)).all()],
        "councils":[{"sigla":x.acronym,"name":x.name} for x in db.scalars(select(Council).order_by(Council.name)).all()],
        "states":[{"uf":x.uf,"name":x.name} for x in db.scalars(select(State).order_by(State.uf)).all()],
        "contracts":[{"id":x.id,"kind":x.kind} for x in db.scalars(select(Contract).order_by(Contract.kind)).all()],
        "sectors":[{"id":x.id,"name":x.name} for x in db.scalars(select(Sector).order_by(Sector.name)).all()],
        "agencies":[{"sigla":x.acronym,"name":x.name} for x in db.scalars(select(Agency).order_by(Agency.name)).all()],
        "municipalities":[{"code":x.code,"name":x.name,"uf":x.uf} for x in db.scalars(select(Municipality).order_by(Municipality.name)).all()]
    }

@app.get("/api/reports/employees.csv")
def export_employees(request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    out = io.StringIO(); writer = csv.writer(out, delimiter=";")
    writer.writerow(["ID","Nome","Matrícula","Categoria","CBO","Unidade CNES","Equipe INE","Turno","Data de entrada","Data de saída","Ativo"])
    for e in db.scalars(select(Employee).where(Employee.access_unit_id == unit_id).order_by(Employee.name)).all():
        writer.writerow([e.id,e.name,e.registration or "",e.category or "",e.cbo_code or "",e.unit_cnes or "",
                         e.team_ine or "",e.shift or "",e.entry_date or "",e.exit_date or "", "Sim" if e.active and not e.exit_date else "Não"])
    out.seek(0)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition":"attachment; filename=funcionarios-markys.csv"})

@app.get("/api/leave-types")
def list_leave_types(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    return [{"id":t.id,"name":t.name,"description":t.description,"days_validity":t.days_validity,"active":t.active}
            for t in db.scalars(select(LeaveType).where(LeaveType.access_unit_id == unit_id).order_by(LeaveType.name)).all()]

@app.post("/api/leave-types", status_code=201)
def create_leave_type(payload: LeaveTypeIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    name = payload.name.strip()
    if db.scalar(select(LeaveType).where(LeaveType.access_unit_id == unit_id).where(LeaveType.name == name)):
        raise HTTPException(409, "Este tipo de folga já existe.")
    item = LeaveType(access_unit_id=unit_id, name=name, description=payload.description, days_validity=payload.days_validity)
    try:
        db.add(item); db.flush(); audit(db, request, "CREATE", "leave_type", item.id, name); db.commit(); db.refresh(item)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Este tipo de folga já existe.")
    return {"id":item.id,"name":item.name,"description":item.description,"days_validity":item.days_validity,"active":item.active}

@app.get("/api/grants")
def list_grants(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    items = db.scalars(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).order_by(LeaveGrant.event_date.desc(), LeaveGrant.id.desc())).all()
    today = date.today()
    return [{"id":g.id,"employee_id":g.employee_id,"employee":g.employee.name,"category":g.employee.category,
             "leave_type_id":g.leave_type_id,"leave_type":g.leave_type.name,"description":g.description,
             "event_date":g.event_date.isoformat(),"valid_until":(g.event_date + timedelta(days=g.leave_type.days_validity)).isoformat(),
             "total_amount":float(g.total_amount),"available_amount":float(g.available_amount),"created_by":g.created_by,
             "expired":today > g.event_date + timedelta(days=g.leave_type.days_validity)} for g in items]

@app.post("/api/grants", status_code=201)
def create_grant(payload: GrantIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    employee = db.scalar(select(Employee).where(Employee.id == payload.employee_id, Employee.access_unit_id == unit_id)); leave_type = db.scalar(select(LeaveType).where(LeaveType.id == payload.leave_type_id, LeaveType.access_unit_id == unit_id))
    if not employee or not employee.active or employee.exit_date is not None: raise HTTPException(404, "Funcionário ativo não encontrado.")
    if not leave_type or not leave_type.active: raise HTTPException(404, "Tipo de folga ativo não encontrado.")
    item = LeaveGrant(access_unit_id=unit_id, employee_id=employee.id, leave_type_id=leave_type.id, description=payload.description,
                      event_date=payload.event_date, total_amount=payload.quantity, available_amount=payload.quantity,
                      created_by=user.username)
    db.add(item); db.flush(); audit(db, request, "CREDIT", "leave_grant", item.id, str(payload.quantity)); db.commit(); db.refresh(item)
    return {"id":item.id,"available_amount":float(item.available_amount)}

@app.get("/api/grants/{grant_id}")
def get_grant(request: Request, grant_id: int, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    grant = db.scalar(select(LeaveGrant).where(LeaveGrant.id == grant_id, LeaveGrant.access_unit_id == unit_id))
    if not grant: raise HTTPException(404, "Crédito de folga não encontrado.")
    return {"id":grant.id,"employee_id":grant.employee_id,"leave_type_id":grant.leave_type_id,
            "description":grant.description,"event_date":grant.event_date.isoformat(),
            "quantity":float(grant.total_amount),"total_amount":float(grant.total_amount),
            "available_amount":float(grant.available_amount)}

@app.put("/api/grants/{grant_id}")
def update_grant(grant_id: int, payload: GrantIn, request: Request,
                 user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    grant = db.scalar(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).where(LeaveGrant.id == grant_id).with_for_update())
    if not grant: raise HTTPException(404, "Crédito de folga não encontrado.")
    employee = db.scalar(select(Employee).where(Employee.id == payload.employee_id, Employee.access_unit_id == unit_id))
    leave_type = db.scalar(select(LeaveType).where(LeaveType.id == payload.leave_type_id, LeaveType.access_unit_id == unit_id))
    if not employee or not employee.active or employee.exit_date is not None:
        raise HTTPException(404, "Funcionário ativo não encontrado.")
    if not leave_type or not leave_type.active:
        raise HTTPException(404, "Tipo de folga ativo não encontrado.")
    used = Decimal(str(grant.total_amount)) - Decimal(str(grant.available_amount))
    has_history = (db.scalar(select(func.count()).select_from(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).where(LeaveHistory.grant_id == grant.id)) or 0) > 0
    if has_history and (payload.employee_id != grant.employee_id or payload.leave_type_id != grant.leave_type_id or payload.event_date != grant.event_date):
        raise HTTPException(409, "Este crédito já tem gozos no histórico. Funcionário, tipo e data do evento não podem ser alterados.")
    if payload.quantity < used:
        raise HTTPException(422, f"A quantidade total não pode ficar abaixo do já utilizado ({used}).")
    grant.employee_id = payload.employee_id
    grant.leave_type_id = payload.leave_type_id
    grant.description = payload.description
    grant.event_date = payload.event_date
    grant.total_amount = payload.quantity
    grant.available_amount = payload.quantity - used
    audit(db, request, "UPDATE_CREDIT", "leave_grant", grant.id, f"total={payload.quantity}; utilizado={used}")
    db.commit()
    return {"id":grant.id,"available_amount":float(grant.available_amount)}

@app.delete("/api/grants/{grant_id}")
def delete_grant(grant_id: int, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    grant = db.scalar(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).where(LeaveGrant.id == grant_id).with_for_update())
    if not grant: raise HTTPException(404, "Crédito de folga não encontrado.")
    if (db.scalar(select(func.count()).select_from(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).where(LeaveHistory.grant_id == grant.id)) or 0) > 0:
        raise HTTPException(409, "Este crédito possui histórico de gozo e não pode ser excluído.")
    audit(db, request, "DELETE_CREDIT", "leave_grant", grant.id, "crédito sem histórico excluído")
    db.delete(grant); db.commit()
    return {"ok":True}

@app.get("/api/history")
def list_history(request: Request, month: int | None = None, year: int | None = None, category: str | None = None,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    stmt = select(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).join(Employee, LeaveHistory.employee_id == Employee.id).order_by(LeaveHistory.leave_date.desc(), LeaveHistory.id.desc())
    if month is not None:
        if month < 1 or month > 12: raise HTTPException(422, "Mês inválido.")
        stmt = stmt.where(func.extract("month", LeaveHistory.leave_date) == month)
    if year is not None: stmt = stmt.where(func.extract("year", LeaveHistory.leave_date) == year)
    if category: stmt = stmt.where(Employee.category == category)
    items = db.scalars(stmt).all()
    return [{"id":h.id,"employee_id":h.employee_id,"employee":h.employee.name,"category":h.employee.category,"grant_id":h.grant_id,
             "leave_type":h.grant.leave_type.name,"event_date":h.grant.event_date.isoformat(),"valid_until":(h.grant.event_date + timedelta(days=h.grant.leave_type.days_validity)).isoformat(),"leave_date":h.leave_date.isoformat(),"requested_at":h.requested_at.isoformat(),
             "quantity":float(h.amount),"shift":h.shift,"created_by":h.created_by} for h in items]

def _record_leave(payload, request, user, db):
    unit_id = employee_scope(db, request, user)
    # Serialize limit changes and scheduling within this unit.
    db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"), {"unit": unit_id})
    grant = db.scalar(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).where(LeaveGrant.id == payload.grant_id).with_for_update())
    if not grant: raise HTTPException(404, "Crédito de folga não encontrado.")
    leave_type = db.scalar(select(LeaveType).where(LeaveType.id == grant.leave_type_id, LeaveType.access_unit_id == unit_id))
    employee = db.scalar(select(Employee).where(Employee.id == grant.employee_id, Employee.access_unit_id == unit_id))
    if not employee or not leave_type: raise HTTPException(409, "Vínculo de unidade inválido.")
    last_day = grant.event_date + timedelta(days=leave_type.days_validity)
    if payload.leave_date > last_day: raise HTTPException(422, "A data de gozo ultrapassa a validade deste crédito.")
    if payload.leave_date < grant.event_date: raise HTTPException(422, "A data de gozo não pode anteceder o evento que gerou a folga.")
    if db.scalar(select(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).where(LeaveHistory.employee_id == employee.id, LeaveHistory.leave_date == payload.leave_date)):
        raise HTTPException(409, "Já existe uma solicitação para este funcionário nesta data.")
    if payload.quantity > Decimal(str(grant.available_amount)): raise HTTPException(422, "Quantidade maior que o saldo disponível.")
    if employee.category:
        limit = db.scalar(select(LeaveLimit).where(LeaveLimit.access_unit_id == unit_id).where(LeaveLimit.category == employee.category))
        if limit:
            scheduled = db.scalar(select(func.count()).select_from(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).join(Employee).where(
                Employee.category == employee.category, LeaveHistory.leave_date == payload.leave_date)) or 0
            if limit.daily_limit is not None and scheduled >= limit.daily_limit:
                raise HTTPException(409, f"Limite diário da categoria atingido ({limit.daily_limit}).")
    item = LeaveHistory(access_unit_id=unit_id, employee_id=employee.id, grant_id=grant.id, requested_at=payload.requested_at or date.today(),
                        leave_date=payload.leave_date, amount=payload.quantity, shift=payload.shift.strip(),
                        created_by=user.username)
    grant.available_amount = Decimal(str(grant.available_amount)) - payload.quantity
    db.add(item); db.flush(); audit(db, request, "USE", "leave_history", item.id, f"{payload.quantity} em {payload.leave_date}")
    return {"id":item.id,"available_amount":float(grant.available_amount)}

@app.post("/api/history", status_code=201)
def use_leave(payload: UseIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    try:
        result = _record_leave(payload, request, user, db)
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Já existe uma solicitação para este funcionário nesta data.")

@app.post("/api/history/batch", status_code=201)
def use_leave_batch(payload: BatchUseIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    dates=sorted(set(payload.leave_dates))
    if len(dates)!=len(payload.leave_dates) or len({(d.year,d.month) for d in dates})!=1:
        raise HTTPException(422,"Selecione datas distintas do mesmo mês.")
    if payload.quantity not in (Decimal("1"),Decimal("0.5")):
        raise HTTPException(422,"Selecione folga integral ou meia folga.")
    if (payload.quantity==1 and payload.shift!="INTEGRAL") or (payload.quantity==Decimal("0.5") and payload.shift not in ("MANHÃ","TARDE")):
        raise HTTPException(422,"Turno incompatível com a quantidade.")
    try:
        results=[_record_leave(UseIn(grant_id=payload.grant_id,requested_at=payload.requested_at,leave_date=d,quantity=payload.quantity,shift=payload.shift),request,user,db) for d in dates]
        db.commit()
        return {"ids":[r["id"] for r in results],"available_amount":results[-1]["available_amount"]}
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Solicitação duplicada. Nenhuma folga foi registrada.")

@app.delete("/api/history/{history_id}")
def delete_history(history_id: int, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    item = db.scalar(select(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).where(LeaveHistory.id == history_id).with_for_update())
    if not item: raise HTTPException(404, "Registro de histórico não encontrado.")
    grant = db.scalar(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).where(LeaveGrant.id == item.grant_id).with_for_update())
    if not grant: raise HTTPException(409, "Crédito vinculado não encontrado; revise o banco antes de cancelar.")
    grant.available_amount = Decimal(str(grant.available_amount)) + Decimal(str(item.amount))
    audit(db, request, "CANCEL_USE", "leave_history", item.id, "Cancelamento e devolução do saldo")
    db.delete(item); db.commit()
    return {"ok":True,"available_amount":float(grant.available_amount)}

@app.get("/api/limits")
def list_limits(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    return [{"id":x.id,"category":x.category,"daily_limit":x.daily_limit} for x in db.scalars(select(LeaveLimit).where(LeaveLimit.access_unit_id == unit_id).order_by(LeaveLimit.category)).all()]

@app.post("/api/limits")
def save_limit(payload: LimitIn, request: Request, user: User = Depends(operational_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    # Serialize limit changes and scheduling within this unit.
    db.execute(text("SELECT id FROM access_units WHERE id=:unit FOR UPDATE"), {"unit": unit_id})
    item = db.scalar(select(LeaveLimit).where(LeaveLimit.access_unit_id == unit_id).where(LeaveLimit.category == payload.category.strip()))
    if payload.daily_limit is None:
        if item:
            audit(db, request, "DELETE_LIMIT", "leave_limit", item.id, "limite removido")
            db.delete(item); db.commit()
        return {"category":payload.category.strip(),"daily_limit":None}
    if item: item.daily_limit = payload.daily_limit
    else:
        item = LeaveLimit(access_unit_id=unit_id, category=payload.category.strip(), daily_limit=payload.daily_limit); db.add(item)
    db.flush(); audit(db, request, "SET_LIMIT", "leave_limit", item.id, str(payload.daily_limit)); db.commit()
    return {"category":item.category,"daily_limit":item.daily_limit}


@app.get("/api/balances")
def balances(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    rows=[]; today=date.today()
    for e in db.scalars(select(Employee).where(Employee.access_unit_id == unit_id).where(Employee.active.is_(True)).order_by(Employee.name)).all():
        grants=db.scalars(select(LeaveGrant).where(LeaveGrant.access_unit_id == unit_id).where(LeaveGrant.employee_id==e.id)).all()
        for g in grants:
            end=g.event_date+timedelta(days=g.leave_type.days_validity)
            if g.leave_type.active and Decimal(str(g.available_amount)) > 0 and today <= end:
                rows.append({"employee_id":e.id,"employee":e.name,"category":e.category,"leave_type":g.leave_type.name,
                             "event_date":g.event_date.isoformat(),"valid_until":end.isoformat(),"balance":float(g.available_amount)})
    return rows

@app.get("/api/reports/history.csv")
def export_history(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unit_id = employee_scope(db, request, user)
    out=io.StringIO(); writer=csv.writer(out, delimiter=";")
    writer.writerow(["Funcionário","Categoria","Tipo de folga","Data de gozo","Data da solicitação","Quantidade","Turno","Registrado por"])
    for h in db.scalars(select(LeaveHistory).where(LeaveHistory.access_unit_id == unit_id).order_by(LeaveHistory.leave_date.desc())).all():
        writer.writerow([h.employee.name,h.employee.category or "",h.grant.leave_type.name,h.leave_date.isoformat(),
                         h.requested_at.isoformat(),str(h.amount),h.shift,h.created_by])
    out.seek(0)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition":"attachment; filename=historico-folgas.csv"})

@app.get("/api/audit")
def audit_log(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [{"id":a.id,"username":a.username,"action":a.action,"entity":a.entity,"entity_id":a.entity_id,
             "detail":a.detail,"created_at":a.created_at.isoformat()}
            for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(500)).all()]

# Multiunit administration: staging only until migration and tests are complete.
from .multiunit_admin import build_multiunit_admin_router
from .multiunit_scope import select_owner_unit
app.include_router(build_multiunit_admin_router(admin_user, normalize_cpf, hash_password, audit))

class UnitSelectionIn(BaseModel):
    unit_id: int = Field(gt=0)

@app.post("/api/admin/select-unit")
def choose_unit(payload: UnitSelectionIn, request: Request, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    return select_owner_unit(db, request, user, os.getenv("ADMIN_USERNAME", "").strip(), payload.unit_id)

# Expansion tables are created only after the verified multiunit migration.
from . import expansion_models
if not os.getenv("VERCEL"):
    Base.metadata.create_all(bind=engine)
from . import vacations, licenses, expansion_reports, report_exports, expansion_calendar, expansion_dashboard
for module in (vacations, licenses, expansion_calendar):
    app.include_router(module.build_router(current_user, operational_user, employee_scope, audit))
for module in (expansion_reports, report_exports, expansion_dashboard):
    app.include_router(module.build_router(current_user, employee_scope))





from . import play_retro
def play_session(request: Request):
    return request.session.get("play_only") is True and 0 <= int(time.time()) - request.session.get("play_started", 0) < 28800

def play_user(request: Request, db: Session = Depends(get_db)):
    if play_session(request):
        if request.method != "GET" or "/saves/" in request.url.path:
            raise HTTPException(403, "Acesso compartilhado não permite salvamentos no servidor.")
        return None
    return current_user(request, db)

app.include_router(play_retro.build_router(play_user))
