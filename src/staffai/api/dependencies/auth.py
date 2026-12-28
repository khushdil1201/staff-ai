from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status

from staffai.modules.identity.security import decode_token


def get_current_user_id(
    authorization: Annotated[str | None, Header()] = None,
) -> UUID:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required."
        )
    claims = decode_token(authorization.removeprefix("Bearer ").strip(), "access")
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token."
        )
    try:
        return UUID(str(claims["sub"]))
    except (KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token."
        )


CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
