"""Loot filter generation routes, mounted at /api/v1/filters."""

from typing import Annotated

from api.caller import caller_user_id, owns_execution
from api.rate_limit import RateLimiter
from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import PlainTextResponse
from mistralai_capabilities.workflows.client import get_client, start_workflow
from pydantic import BaseModel, Field
from worker.lootfilter.models import (
    GenerateFilterInput,
    GenerateFilterOutput,
    PriceInfo,
    ValidationIssue,
)
from worker.lootfilter.syntax import parse_filter
from worker.lootfilter.validate import check_high_value_invariant, validate_filter_text
from worker.workflows.generate_filter import GenerateFilterWorkflow

router = APIRouter(tags=["filters"])

# Each generation spends two LLM calls and several poe.ninja requests. The
# limiter is in-memory: fine for one replica, see api.rate_limit for production.
_generate_limiter = RateLimiter(max_calls=5, window_seconds=600.0)

CallerId = Annotated[str, Depends(caller_user_id)]


class GenerateResponse(BaseModel):
    execution_id: str


class FilterStatusResponse(BaseModel):
    execution_id: str
    status: str
    result: GenerateFilterOutput | None = None


class ValidateRequest(BaseModel):
    filter_text: str
    high_value_names: list[str] = Field(default_factory=list)


class ValidateResponse(BaseModel):
    issues: list[ValidationIssue]


@router.post("", operation_id="generate_filter", summary="Start a filter generation run")
async def generate(input: GenerateFilterInput, caller_id: CallerId) -> GenerateResponse:
    if not _generate_limiter.allow(caller_id):
        raise HTTPException(
            status_code=429,
            detail="generation rate limit reached; wait a few minutes before retrying",
        )
    run = await start_workflow(GenerateFilterWorkflow, input, wait_for_result=False)
    return GenerateResponse(execution_id=run.execution_id)


@router.post("/validate", operation_id="validate_filter", summary="Validate filter text (editor)")
async def validate(request: ValidateRequest) -> ValidateResponse:
    issues = validate_filter_text(request.filter_text)
    plan, _notes = parse_filter(request.filter_text)
    high_value = [PriceInfo(name=name, chaos_value=0.0, kind="item") for name in request.high_value_names]
    issues.extend(check_high_value_invariant(plan, high_value))
    return ValidateResponse(issues=issues)


async def _load_execution(execution_id: str, caller_id: str) -> tuple[str, GenerateFilterOutput | None]:
    client = await get_client()
    execution = await client.workflows.executions.get_workflow_execution_async(execution_id=execution_id)
    if not owns_execution(getattr(execution, "user_id", None), caller_id):
        raise HTTPException(status_code=403, detail="this run belongs to another user")
    status = getattr(execution.status, "value", None) or str(execution.status)
    result = None
    if isinstance(execution.result, dict):
        result = GenerateFilterOutput(**execution.result)
    return status, result


@router.get("/{execution_id}", operation_id="get_filter_status", summary="Poll a generation run")
async def get_status(execution_id: Annotated[str, Path(min_length=1)], caller_id: CallerId) -> FilterStatusResponse:
    status, result = await _load_execution(execution_id, caller_id)
    return FilterStatusResponse(execution_id=execution_id, status=status, result=result)


@router.get(
    "/{execution_id}/download",
    operation_id="download_filter",
    summary="Download the generated .filter file",
)
async def download(execution_id: Annotated[str, Path(min_length=1)], caller_id: CallerId) -> PlainTextResponse:
    status, result = await _load_execution(execution_id, caller_id)
    if result is None:
        raise HTTPException(status_code=409, detail=f"run {execution_id} has no result yet (status: {status})")
    if not result.filter_text.strip():
        raise HTTPException(status_code=409, detail="this run produced no filter; see its issues")
    return PlainTextResponse(
        result.filter_text,
        headers={"Content-Disposition": 'attachment; filename="MistralLootFilter.filter"'},
    )
