from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.schemas.common import InputModel


class LoginIn(InputModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class SessionOut(BaseModel):
    username: str
    csrf_token: str
