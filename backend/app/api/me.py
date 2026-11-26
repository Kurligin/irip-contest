from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import current_user
from app.models import User

router = APIRouter(prefix="/api")


class Me(BaseModel):
    name: str
    role: Literal["teacher", "student"]


@router.get("/me")
def me(user: Annotated[User, Depends(current_user)]) -> Me:
    return Me(name=user.name, role="teacher" if user.is_teacher else "student")
