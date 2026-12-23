"""Signed-in feature routes, mounted at /api/v1.

The access rule cascades to everything beneath this package: a route here
requires a caller credential, which only the app gateway supplies after a
Mistral sign-in. The anonymous routes (health probes) live under `internal`.
"""

from fastapi import Depends, HTTPException
from utils.mistral import CallerCredentials, CallerNotAuthenticatedError, caller_credentials


def require_caller() -> CallerCredentials:
    try:
        credentials = caller_credentials()
    except CallerNotAuthenticatedError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="No caller credential: open the app through its gateway to sign in.",
        )
    return credentials


dependencies = (Depends(require_caller),)
