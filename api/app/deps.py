from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .auth import read_token
from .db import SessionLocal
from .models import Project, User


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in required")
    token = authorization.split(" ", 1)[1].strip()
    try:
        user_id = read_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Session expired")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


def owned_project(project_id: int, user: User, db: Session) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
