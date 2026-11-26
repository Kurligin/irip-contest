from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import CourseTeacher, User


def current_user(
    request: Request, session: Annotated[Session, Depends(get_session)]
) -> User:
    user_id = request.session.get("user_id")
    user = session.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "not logged in")
    return user


def require_teacher(user: User, course_id: int, session: Session) -> None:
    """403 unless the last launch of this course by the user was as an instructor."""
    if session.get(CourseTeacher, (user.id, course_id)) is None:
        raise HTTPException(403, "teachers of this course only")
