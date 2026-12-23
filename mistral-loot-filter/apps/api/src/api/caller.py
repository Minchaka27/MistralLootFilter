"""The signed-in caller's identity, for ownership checks and rate limiting.

Runs started from this API go out through the gateway as the caller, so the
platform records the caller's user id on the execution; reading it back here
lets a route verify that an execution or a set of OAuth tokens belongs to the
person asking.
"""

import httpx
from fastapi import HTTPException
from utils.mistral import CallerNotAuthenticatedError, caller_credentials


async def caller_user_id() -> str:
    """The Mistral user id of the caller being served, from the identity endpoint."""
    try:
        credentials = caller_credentials()
    except CallerNotAuthenticatedError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    if credentials is None:
        raise HTTPException(status_code=401, detail="No caller credential: sign in through the gateway.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            response = await client.get(
                f"{credentials.server_url}/v1/users/me",
                headers={"Authorization": f"Bearer {credentials.token}"},
            )
            response.raise_for_status()
            user_id = response.json().get("id")
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(
            status_code=502, detail=f"could not resolve the caller identity: {error}"
        ) from error
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=502, detail="the identity response carries no user id")
    return user_id


def owns_execution(execution_user_id: str | None, caller_id: str) -> bool:
    """Fail closed: an execution with no recorded owner belongs to no caller."""
    return execution_user_id is not None and execution_user_id == caller_id
