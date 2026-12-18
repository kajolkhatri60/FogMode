"""API Gateway HTTP API handler for passenger journey operations."""

import base64
import binascii
import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import boto3
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.models.journey import (
    CreateJourneyRequest,
    JourneyStatus,
)
from backend.repositories.journey import (
    DynamoJourneyRepository,
    hash_owner_token,
)
from backend.services.journey import (
    IdempotencyConflictError,
    JourneyConflictError,
    JourneyNotFoundError,
    JourneyService,
    creation_identity,
)
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.replay_resolver import (
    InvalidConnectionError,
    JourneyDataUnavailableError,
    ReplayJourneyResolver,
)

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024


class EndJourneyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        JourneyStatus.COMPLETED,
        JourneyStatus.CANCELLED,
    ]

    expected_version: int = Field(
        strict=True,
        ge=1,
    )


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)

        self.status = status
        self.code = code
        self.message = message
        self.retryable = retryable


def _response(
    status: int,
    body: dict[str, Any],
) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(body),
    }


def _error_response(
    error: ApiError,
    request_id: str,
) -> dict[str, Any]:
    return _response(
        error.status,
        {
            "error": {
                "code": error.code,
                "message": error.message,
                "request_id": request_id,
                "retryable": error.retryable,
            }
        },
    )


def _headers(event: dict[str, Any]) -> dict[str, str]:
    headers = event.get("headers") or {}

    return {
        name.lower(): value
        for name, value in headers.items()
        if isinstance(name, str) and isinstance(value, str)
    }


def _owner_token(headers: dict[str, str]) -> str:
    authorization = headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")

    if not separator or scheme.lower() != "bearer":
        raise ApiError(
            401,
            "UNAUTHENTICATED",
            "A valid guest bearer token is required.",
        )

    try:
        hash_owner_token(token)
    except ValueError as error:
        raise ApiError(
            401,
            "UNAUTHENTICATED",
            "Invalid guest bearer token.",
        ) from error

    return token


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")

    if not isinstance(raw, str):
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "A JSON request body is required.",
        )

    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(
                raw,
                validate=True,
            ).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as error:
            raise ApiError(
                400,
                "INVALID_REQUEST",
                "Invalid request body encoding.",
            ) from error

    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        raise ApiError(
            413,
            "INVALID_REQUEST",
            "Request body is too large.",
        )

    try:
        parsed = json.loads(raw)
    except ValueError as error:
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "Malformed JSON request body.",
        ) from error

    if not isinstance(parsed, dict):
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "Request body must be a JSON object.",
        )

    return parsed


def handle_request(
    event: dict[str, Any],
    service: JourneyService,
) -> dict[str, Any]:
    """Handle an HTTP API event using injected journey dependencies."""

    request_context = event.get("requestContext") or {}

    request_id = request_context.get(
        "requestId"
    ) or str(uuid4())

    method = (
        request_context.get("http") or {}
    ).get("method", "")

    path = event.get("rawPath", "")

    try:
        collection = path == "/v1/journeys"

        match = re.fullmatch(
            r"/v1/journeys/([A-Za-z0-9_-]{1,128})",
            path,
        )

        if not collection and match is None:
            raise ApiError(
                404,
                "NOT_FOUND",
                "Endpoint not found.",
            )

        headers = _headers(event)
        owner_token = _owner_token(headers)

        if collection and method == "POST":
            key = headers.get("idempotency-key", "")

            try:
                creation_identity(owner_token, key)
            except ValueError as error:
                raise ApiError(
                    400,
                    "INVALID_REQUEST",
                    "A valid Idempotency-Key header is required.",
                ) from error

            try:
                request = CreateJourneyRequest.model_validate(
                    _parse_body(event)
                )
            except ValidationError as error:
                raise ApiError(
                    422,
                    "INVALID_CONNECTION",
                    "Invalid journey request.",
                ) from error

            journey = service.create(
                request,
                owner_token,
                key,
            )

            return _response(
                201,
                journey.model_dump(mode="json"),
            )

        if match is not None:
            journey_id = match.group(1)

            if method == "GET":
                journey = service.get(
                    journey_id,
                    owner_token,
                )

                return _response(
                    200,
                    journey.model_dump(mode="json"),
                )

            if method == "PATCH":
                try:
                    request = EndJourneyRequest.model_validate(
                        _parse_body(event)
                    )
                except ValidationError as error:
                    raise ApiError(
                        400,
                        "INVALID_REQUEST",
                        "Invalid journey update request.",
                    ) from error

                journey = service.end(
                    journey_id,
                    owner_token,
                    request.expected_version,
                    request.status,
                )

                return _response(
                    200,
                    journey.model_dump(mode="json"),
                )

        raise ApiError(
            405,
            "METHOD_NOT_ALLOWED",
            "Method not supported.",
        )

    except ApiError as error:
        return _error_response(error, request_id)

    except JourneyNotFoundError:
        return _error_response(
            ApiError(
                404,
                "NOT_FOUND",
                "Journey not found.",
            ),
            request_id,
        )

    except JourneyConflictError:
        return _error_response(
            ApiError(
                409,
                "VERSION_CONFLICT",
                "Journey changed. Fetch the latest status and retry.",
                retryable=True,
            ),
            request_id,
        )

    except IdempotencyConflictError:
        return _error_response(
            ApiError(
                409,
                "IDEMPOTENCY_CONFLICT",
                "Idempotency key was used with different input.",
            ),
            request_id,
        )

    except InvalidConnectionError:
        return _error_response(
            ApiError(
                422,
                "INVALID_CONNECTION",
                "Requested connection is not supported.",
            ),
            request_id,
        )

    except JourneyDataUnavailableError:
        return _error_response(
            ApiError(
                503,
                "DATA_UNAVAILABLE",
                "Required journey data is unavailable.",
                retryable=True,
            ),
            request_id,
        )

    # API boundary: sanitize unexpected failures before responding.
    except Exception as error:  # noqa: BLE001
        logger.error(
            "Journey API failure type=%s request_id=%s",
            type(error).__name__,
            request_id,
        )

        return _error_response(
            ApiError(
                500,
                "INTERNAL_ERROR",
                "An unexpected backend error occurred.",
            ),
            request_id,
        )


@lru_cache(maxsize=1)
def _build_service() -> JourneyService:
    table_name = os.environ["JOURNEY_TABLE_NAME"]

    table = boto3.resource("dynamodb").Table(table_name)

    repository = DynamoJourneyRepository(table)

    fixture_path = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "scenarios"
        / "journey_normal.json"
    )

    replay_resolver = ReplayJourneyResolver(
        fixture_path=fixture_path,
        enabled=(os.environ.get("FOGMODE_REPLAY_ENABLED", "false").lower() == "true"),
    )

    # Keep LIVE fail-closed (503) until RailwayRefreshService is wired.
    resolver = CompositeJourneyResolver(
        replay_resolver=replay_resolver,
        refresh_service=None,
        live_enabled=False,
    )

    return JourneyService(
        repository=repository,
        resolver=resolver,
    )


def lambda_handler(
    event: dict[str, Any],
    context: Any,
) -> dict[str, Any]:
    return handle_request(
        event,
        _build_service(),
    )
