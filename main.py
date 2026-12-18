
import logging
from pathlib import Path
from typing import Literal

from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    status,
    Query,
    Request,
    Response,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.connection import create_database, get_db
from database.models import User, Draft, Hero, Item, DraftPick, DraftPickItem
from schemas.draft import DraftCreate, DraftUpdate, DraftResponse
from schemas.auth import UserRegister, UserLogin, UserResponse, TokenResponse
from auth.security import get_password_hash, verify_password, create_access_token
from auth.dependencies import get_current_user


# =========================
# LOGGING
# =========================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler("draftmaster.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

logger = logging.getLogger("draftmaster")


# =========================
# APP
# =========================

app = FastAPI(
    title="DraftMaster API",
    description="API для создания и анализа драфтов Dota 2",
    version="2.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count", "X-Limit", "X-Offset"],
)


@app.on_event("startup")
def startup():
    create_database()
    logger.info("DraftMaster API started")


# =========================
# ERROR HANDLING
# =========================

@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    logger.warning(
        "HTTP error %s at %s %s: %s",
        exc.status_code,
        request.method,
        request.url.path,
        exc.detail,
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "code": exc.status_code,
                "message": exc.detail,
            },
        },
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    logger.warning(
        "Validation error at %s %s: %s",
        request.method,
        request.url.path,
        exc.errors(),
    )

    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {
                "code": 422,
                "message": "Ошибка проверки входных данных",
                "details": exc.errors(),
            },
        },
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(request: Request, exc: SQLAlchemyError):
    logger.exception(
        "Database error at %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "code": 500,
                "message": "Ошибка базы данных",
            },
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    logger.exception(
        "Unhandled error at %s %s",
        request.method,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "code": 500,
                "message": "Внутренняя ошибка сервера",
            },
        },
    )


# =========================
# SCHEMAS
# =========================

class PickCreate(BaseModel):
    hero_id: int
    team: Literal["radiant", "dire"]
    role: str | None = Field(default=None, max_length=30)
    pick_order: int = Field(ge=1, le=10)


class BuildItem(BaseModel):
    slot: int = Field(ge=0, le=8)
    item_id: int


class BuildUpdate(BaseModel):
    items: list[BuildItem] = Field(max_length=9)


# =========================
# HELPERS
# =========================

def set_pagination_headers(
    response: Response,
    total: int,
    limit: int,
    offset: int,
):
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)


def owned_draft(db: Session, draft_id: int, user_id: int) -> Draft:
    draft = db.query(Draft).filter(
        Draft.id == draft_id,
        Draft.user_id == user_id,
    ).first()

    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")

    return draft


def owned_pick(db: Session, pick_id: int, user_id: int) -> DraftPick:
    pick = (
        db.query(DraftPick)
        .join(Draft, DraftPick.draft_id == Draft.id)
        .filter(
            DraftPick.id == pick_id,
            Draft.user_id == user_id,
        )
        .first()
    )

    if pick is None:
        raise HTTPException(status_code=404, detail="Draft pick not found")

    return pick


# =========================
# GENERAL
# =========================

@app.get("/")
def root():
    return {"message": "DraftMaster API is running"}


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


# =========================
# AUTH
# =========================

@app.post(
    "/api/v1/auth/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(data: UserRegister, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == data.username).first():
        raise HTTPException(status_code=409, detail="Username already exists")

    if db.query(User).filter(User.email == str(data.email)).first():
        raise HTTPException(status_code=409, detail="Email already exists")

    user = User(
        username=data.username,
        email=str(data.email),
        password_hash=get_password_hash(data.password),
    )

    db.add(user)

    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username or email already exists",
        )

    return user


@app.post("/api/v1/auth/login", response_model=TokenResponse)
def login_user(data: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == str(data.email)).first()

    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {
        "access_token": create_access_token(user.id),
        "token_type": "bearer",
    }


@app.get("/api/v1/auth/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


# =========================
# DRAFTS
# =========================

@app.get("/api/v1/drafts", response_model=list[DraftResponse])
def get_drafts(
    response: Response,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None, max_length=100),
    sort_by: Literal["id", "title", "created_at"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Draft).filter(Draft.user_id == current_user.id)

    if search:
        query = query.filter(Draft.title.ilike(f"%{search}%"))

    total = query.count()

    sort_column = getattr(Draft, sort_by)

    query = query.order_by(
        sort_column.asc() if order == "asc" else sort_column.desc()
    )

    drafts = query.offset(offset).limit(limit).all()

    set_pagination_headers(response, total, limit, offset)

    return drafts


@app.get("/api/v1/drafts/{draft_id}", response_model=DraftResponse)
def get_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return owned_draft(db, draft_id, current_user.id)


@app.post(
    "/api/v1/drafts",
    response_model=DraftResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_draft(
    data: DraftCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    draft = Draft(user_id=current_user.id, title=data.title)

    db.add(draft)
    db.commit()
    db.refresh(draft)

    return draft


@app.put("/api/v1/drafts/{draft_id}", response_model=DraftResponse)
def update_draft(
    draft_id: int,
    data: DraftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    draft = owned_draft(db, draft_id, current_user.id)

    update_data = data.model_dump(exclude_unset=True)

    if "title" in update_data:
        draft.title = update_data["title"]

    db.commit()
    db.refresh(draft)

    return draft


@app.delete("/api/v1/drafts/{draft_id}", status_code=204)
def delete_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    draft = owned_draft(db, draft_id, current_user.id)

    db.delete(draft)
    db.commit()

    return None


# =========================
# HEROES
# =========================

@app.get("/api/v1/heroes")
def get_heroes(
    response: Response,
    search: str | None = Query(None, max_length=100),
    attribute: str | None = None,
    limit: int = Query(150, ge=1, le=300),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Hero)

    if search:
        query = query.filter(Hero.localized_name.ilike(f"%{search}%"))

    if attribute:
        query = query.filter(Hero.primary_attribute == attribute)

    total = query.count()

    heroes = (
        query.order_by(Hero.localized_name)
        .offset(offset)
        .limit(limit)
        .all()
    )

    set_pagination_headers(response, total, limit, offset)

    return [
        {
            "id": hero.id,
            "name": hero.localized_name or hero.name,
            "internal_name": hero.name,
            "attribute": hero.primary_attribute,
            "attack_type": hero.attack_type,
            "roles": hero.roles,
            "image_url": hero.image_url,
        }
        for hero in heroes
    ]


# =========================
# ITEMS
# =========================

@app.get("/api/v1/items")
def get_items(
    response: Response,
    search: str | None = Query(None, max_length=100),
    limit: int = Query(300, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Item)

    if search:
        query = query.filter(Item.localized_name.ilike(f"%{search}%"))

    total = query.count()

    items = (
        query.order_by(Item.localized_name)
        .offset(offset)
        .limit(limit)
        .all()
    )

    set_pagination_headers(response, total, limit, offset)

    return [
        {
            "id": item.id,
            "name": item.localized_name,
            "image_url": item.image_url,
            "cost": item.cost,
        }
        for item in items
    ]


# =========================
# DRAFT PICKS
# =========================

@app.post("/api/v1/drafts/{draft_id}/picks", status_code=201)
def add_pick(
    draft_id: int,
    data: PickCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    owned_draft(db, draft_id, current_user.id)

    hero = db.get(Hero, data.hero_id)

    if hero is None:
        raise HTTPException(status_code=404, detail="Hero not found")

    duplicate = db.query(DraftPick).filter(
        DraftPick.draft_id == draft_id,
        DraftPick.hero_id == data.hero_id,
    ).first()

    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="This hero is already picked",
        )

    pick = DraftPick(
        draft_id=draft_id,
        hero_id=data.hero_id,
        team=data.team,
        role=data.role,
        pick_order=data.pick_order,
    )

    db.add(pick)
    db.commit()
    db.refresh(pick)

    return {
        "id": pick.id,
        "hero_id": hero.id,
        "hero_name": hero.localized_name or hero.name,
        "team": pick.team,
        "role": pick.role,
        "pick_order": pick.pick_order,
        "items": [],
    }


@app.get("/api/v1/drafts/{draft_id}/picks")
def get_picks(
    draft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    owned_draft(db, draft_id, current_user.id)

    picks = (
        db.query(DraftPick)
        .options(
            joinedload(DraftPick.hero),
            joinedload(DraftPick.items).joinedload(DraftPickItem.item),
        )
        .filter(DraftPick.draft_id == draft_id)
        .order_by(DraftPick.pick_order)
        .all()
    )

    return [
        {
            "id": pick.id,
            "hero_id": pick.hero_id,
            "hero_name": pick.hero.localized_name or pick.hero.name,
            "hero_image": pick.hero.image_url,
            "team": pick.team,
            "role": pick.role,
            "pick_order": pick.pick_order,
            "items": [
                {
                    "slot": pi.slot,
                    "item_id": pi.item_id,
                    "item_name": pi.item.localized_name,
                    "image_url": pi.item.image_url,
                }
                for pi in pick.items
            ],
        }
        for pick in picks
    ]


@app.put("/api/v1/picks/{pick_id}/items")
def update_build(
    pick_id: int,
    data: BuildUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pick = owned_pick(db, pick_id, current_user.id)

    slots = [entry.slot for entry in data.items]

    if len(slots) != len(set(slots)):
        raise HTTPException(
            status_code=422,
            detail="Each inventory slot must be unique",
        )

    item_ids = {entry.item_id for entry in data.items}

    found_ids = (
        {
            row[0]
            for row in db.query(Item.id).filter(Item.id.in_(item_ids)).all()
        }
        if item_ids
        else set()
    )

    if found_ids != item_ids:
        raise HTTPException(
            status_code=404,
            detail="One or more items were not found",
        )

    db.query(DraftPickItem).filter(
        DraftPickItem.draft_pick_id == pick.id
    ).delete()

    for entry in data.items:
        db.add(
            DraftPickItem(
                draft_pick_id=pick.id,
                item_id=entry.item_id,
                slot=entry.slot,
            )
        )

    db.commit()

    return {
        "status": "saved",
        "pick_id": pick.id,
        "items_count": len(data.items),
    }


@app.delete("/api/v1/picks/{pick_id}", status_code=204)
def delete_pick(
    pick_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pick = owned_pick(db, pick_id, current_user.id)

    db.delete(pick)
    db.commit()

    return None


# =========================
# FRONTEND
# =========================

@app.get("/app", include_in_schema=False)
def frontend():
    return FileResponse(
        Path(__file__).resolve().parent / "frontend" / "index.html"
    )


@app.get("/builder", include_in_schema=False)
def builder_frontend():
    return FileResponse(
        Path(__file__).resolve().parent / "frontend" / "builder.html"
    )
