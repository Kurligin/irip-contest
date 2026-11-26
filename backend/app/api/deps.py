from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import User


def current_user(
    request: Request, session: Annotated[Session, Depends(get_session)]
) -> User:
    user_id = request.session.get("user_id")
    user = session.get(User, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "not logged in")
    return user


def require_teacher(request: Request, user: User, course_id: int) -> None:
    """403 unless the user launched this course as an instructor in this session."""
    if not user.is_teacher or course_id not in request.session.get(
        "teacher_courses", []
    ):
        raise HTTPException(403, "teachers of this course only")
