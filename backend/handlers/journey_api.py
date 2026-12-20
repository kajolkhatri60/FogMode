from backend.services.navigation_service import navigation_route
from backend.services.timetable_service import search_timetable

"""API Gateway HTTP API handler for passenger journey operations."""

import base64
import binascii
import json
import logging
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.models.journey import (
    CreateJourneyRequest,
    JourneyStatus,
)
from backend.repositories.journey import (
    DynamoJourneyRepository,
    hash_owner_token,
)
from backend.services.family_sharing import (
    FamilySharingService,
    ShareError,
)
from backend.services.journey import (
    IdempotencyConflictError,
    JourneyConflictError,
    JourneyNotFoundError,
    JourneyService,
    creation_identity,
)
from backend.services.live_resolver import CompositeJourneyResolver
from backend.services.passenger_feedback import (
    FeedbackError,
    FeedbackRequest,
    PassengerFeedbackService,
)
from backend.services.porter_service import (
    PorterError,
    PorterService,
)
from backend.services.replay_resolver import (
    InvalidConnectionError,
    JourneyDataUnavailableError,
    ReplayJourneyResolver,
    replay_day_offset,
)

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024


class CreateShareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_in_seconds: int = Field(
        default=3600,
        strict=True,
        ge=60,
        le=86400,
    )


class PorterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_id: str = Field(min_length=1, max_length=128)
    expected_version: int = Field(strict=True, ge=1)


class PorterVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    otp: str = Field(pattern=r"^[0-9]{6}$")


class PorterUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["AT_PICKUP", "CANCELLED", "COMPLETED"]


class SwitchJourneyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_id: str = Field(
        min_length=1,
        max_length=128,
    )
    expected_version: int = Field(strict=True, ge=1)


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

    request_id = request_context.get("requestId") or str(uuid4())

    method = (request_context.get("http") or {}).get("method", "")

    path = event.get("rawPath", "")

    try:
        train_search_route = path == "/v1/trains/search"
        journey_search_route = path == "/v1/journeys/search"
        navigation_search_route = path == "/v1/navigation/route"

        collection = path == "/v1/journeys"
        replay_route = path == "/v1/replay/scenarios"
        rescue_match = re.fullmatch(r"/v1/journeys/([A-Za-z0-9_-]{1,128})/rescue", path)
        match = re.fullmatch(r"/v1/journeys/([A-Za-z0-9_-]{1,128})", path)
        switch_match = re.fullmatch(
            r"/v1/journeys/([A-Za-z0-9_-]{1,128})/switch",
            path,
        )

        porter_match = re.fullmatch(
            r"/v1/journeys/([A-Za-z0-9_-]{1,128})"
            r"/porter-bookings"
            r"(?:/([a-f0-9]{32})(/verify)?)?",
            path,
        )

        shared_route = path == "/v1/shared/journey"

        share_match = re.fullmatch(
            r"/v1/journeys/([A-Za-z0-9_-]{1,128})"
            r"/share(?:/([a-f0-9]{64}))?",
            path,
        )

        feedback_match = re.fullmatch(
            r"/v1/journeys/([A-Za-z0-9_-]{1,128})/feedback",
            path,
        )

        if (
            not collection
            and not replay_route
            and not train_search_route
            and not journey_search_route
            and not navigation_search_route
            and rescue_match is None
            and switch_match is None
            and porter_match is None
            and not shared_route
            and share_match is None
            and feedback_match is None
            and match is None
        ):
            raise ApiError(404, "NOT_FOUND", "Endpoint not found.")

        headers = _headers(event)
        owner_token = _owner_token(headers)
        operator = owner_token.startswith("porter_")

        if operator and porter_match is None:
            raise ApiError(
                403,
                "FORBIDDEN",
                "Porter authorization is limited to assistance.",
            )

        if train_search_route or journey_search_route or navigation_search_route:
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")

            query = event.get("queryStringParameters") or {}

            try:
                if navigation_search_route:
                    navigation_journey_id = query.get("journey_id")

                    navigation_journey = (
                        service.get(
                            navigation_journey_id,
                            owner_token,
                        )
                        if navigation_journey_id
                        else None
                    )

                    result = navigation_route(
                        query,
                        journey=navigation_journey,
                    )
                else:
                    result = search_timetable(
                        query,
                        connections=journey_search_route,
                    )

            except (ValueError, TypeError) as error:
                raise ApiError(
                    400,
                    "INVALID_REQUEST",
                    "Invalid search or navigation parameters.",
                ) from error

            return _response(200, result)

        if replay_route:
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")
            qs = event.get("queryStringParameters") or {}
            scenario_raw = qs.get("scenario")
            step_raw = qs.get("step", "0")
            try:
                step_idx = int(step_raw)
            except (TypeError, ValueError) as error:
                raise ApiError(
                    400, "INVALID_REQUEST", "step must be an integer."
                ) from error
            scenarios = [s.value for s in ReplayScenarioId]
            if not scenario_raw:
                return _response(
                    200,
                    {"scenarios": scenarios, "data_mode": "REPLAY"},
                )
            try:
                scenario_id = ReplayScenarioId(scenario_raw)
            except ValueError as error:
                raise ApiError(
                    400, "INVALID_REQUEST", "Unknown replay scenario."
                ) from error
            base_now = REPLAY_BASE_TIME + replay_day_offset(
                REPLAY_BASE_TIME,
                datetime.now(UTC),
            )
            steps = build_replay_steps(scenario_id, base_now)

            if not 0 <= step_idx < len(steps):
                raise ApiError(
                    400,
                    "INVALID_REQUEST",
                    "Unknown replay step.",
                )

            step, assessment = evaluate_replay_step(
                scenario_id,
                step_idx,
                base_now,
            )
            return _response(
                200,
                {
                    "scenario": scenario_id.value,
                    "data_mode": "REPLAY",
                    "base_time": base_now.isoformat(),
                    "offset_minutes": step.offset_minutes,
                    "step_index": step.step_index,
                    "total_steps": len(steps),
                    "label": step.label,
                    "platform_changed": step.platform_changed,
                    "plan_b_recommended": step.plan_b_recommended,
                    "assessment": assessment.model_dump(mode="json"),
                },
            )

        if shared_route or share_match is not None:
            if service.activity_table is None:
                raise ApiError(503, "DATA_UNAVAILABLE", "Sharing unavailable.")

            sharing = FamilySharingService(
                service.activity_table,
                service.repository.table,
            )

            epoch = int(service.clock().timestamp())

            try:
                if shared_route and method == "GET":
                    return _response(
                        200,
                        sharing.read(owner_token, epoch),
                    )

                if share_match is not None:
                    journey_id, share_id = share_match.groups()

                    journey = service.get(journey_id, owner_token)

                    if share_id is None and method == "POST":
                        request = CreateShareRequest.model_validate(_parse_body(event))
                        return _response(
                            201,
                            sharing.create(
                                journey,
                                owner_token,
                                request.expires_in_seconds,
                                epoch,
                            ),
                        )

                    if share_id and method == "DELETE":
                        sharing.revoke(
                            journey_id,
                            owner_token,
                            share_id,
                        )
                        return {
                            "statusCode": 204,
                            "headers": {"Cache-Control": "no-store"},
                            "body": "",
                        }

            except ValidationError as error:
                raise ApiError(
                    400, "INVALID_REQUEST", "Invalid sharing request."
                ) from error

            except ShareError as error:
                raise ApiError(
                    error.status,
                    "SHARE_UNAVAILABLE",
                    str(error),
                ) from error

            raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")

        if feedback_match is not None:
            if method != "POST":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")

            journey_id = feedback_match.group(1)
            journey = service.get(journey_id, owner_token)

            if service.activity_table is None:
                raise ApiError(503, "DATA_UNAVAILABLE", "Feedback unavailable.")

            key = headers.get("idempotency-key", "")

            try:
                creation_identity(owner_token, key)

                request = FeedbackRequest.model_validate(_parse_body(event))

            except (ValidationError, ValueError) as error:
                raise ApiError(
                    400, "INVALID_REQUEST", "Invalid feedback request."
                ) from error

            try:
                feedback = PassengerFeedbackService(service.activity_table).submit(
                    journey,
                    request,
                    owner_token,
                    key,
                    service.clock(),
                )

            except FeedbackError as error:
                raise ApiError(
                    error.status,
                    "FEEDBACK_ERROR",
                    str(error),
                ) from error

            return _response(202, feedback)

        if porter_match is not None:
            journey_id, booking_id, verify_route = porter_match.groups()

            if service.activity_table is None:
                raise ApiError(
                    503,
                    "DATA_UNAVAILABLE",
                    "Assistance service unavailable.",
                )

            porter = PorterService(service.activity_table)
            now = service.clock()
            epoch = int(now.timestamp())

            try:
                operator_booking = None

                if operator:
                    if booking_id is None:
                        raise ApiError(403, "FORBIDDEN", "Invalid porter operation.")

                    operator_booking = porter.authorize_operator(
                        journey_id,
                        booking_id,
                        owner_token,
                        epoch,
                    )

                    if method == "GET" and not verify_route:
                        return _response(200, operator_booking)

                    journey = service.repository.get_for_assistance(journey_id, epoch)
                    if (
                        journey is None
                        or journey.status.value != "ACTIVE"
                        or journey.data_mode.value != "REPLAY"
                    ):
                        raise PorterError(409, "Journey is no longer active.")
                else:
                    journey = service.get(journey_id, owner_token)

                if booking_id is None and method == "POST":
                    request = PorterRequest.model_validate(_parse_body(event))
                    return _response(
                        201,
                        porter.request(
                            journey,
                            request.option_id,
                            request.expected_version,
                            now,
                        ),
                    )

                if booking_id and verify_route and method == "POST":
                    if not operator:
                        raise ApiError(
                            403,
                            "FORBIDDEN",
                            "Only the assigned porter can verify pickup.",
                        )

                    if operator_booking["tracking_stage"] != "AT_PICKUP":
                        raise PorterError(
                            409, "Confirm arrival before verifying pickup."
                        )

                    request = PorterVerifyRequest.model_validate(_parse_body(event))
                    return _response(
                        200,
                        porter.verify(journey, booking_id, request.otp, epoch),
                    )

                if booking_id and not verify_route:
                    if method == "GET":
                        return _response(
                            200,
                            porter.get(journey_id, booking_id, epoch),
                        )

                    if method == "PATCH":
                        request = PorterUpdateRequest.model_validate(_parse_body(event))

                        if request.status == "AT_PICKUP":
                            if not operator:
                                raise ApiError(
                                    403,
                                    "FORBIDDEN",
                                    "Only the assigned porter can confirm arrival.",
                                )
                            return _response(
                                200,
                                porter.mark_arrived(journey_id, booking_id, epoch),
                            )

                        if request.status == "COMPLETED" and not operator:
                            raise ApiError(
                                403,
                                "FORBIDDEN",
                                "Only the assigned porter can complete assistance.",
                            )

                        if request.status == "CANCELLED" and operator:
                            raise ApiError(
                                403,
                                "FORBIDDEN",
                                "Only the passenger can cancel this booking.",
                            )

                        return _response(
                            200,
                            porter.update_status(
                                journey_id,
                                booking_id,
                                request.status,
                                epoch,
                            ),
                        )

            except ValidationError as error:
                raise ApiError(
                    400, "INVALID_REQUEST", "Invalid assistance request."
                ) from error

            except PorterError as error:
                codes = {
                    400: "INVALID_REQUEST",
                    404: "NOT_FOUND",
                    409: "BOOKING_CONFLICT",
                }
                raise ApiError(
                    error.status,
                    codes.get(error.status, "ASSISTANCE_ERROR"),
                    str(error),
                ) from error

            raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")

        if switch_match is not None:
            if method != "POST":
                raise ApiError(
                    405,
                    "METHOD_NOT_ALLOWED",
                    "Method not allowed.",
                )

            try:
                request = SwitchJourneyRequest.model_validate(_parse_body(event))
            except ValidationError as error:
                raise ApiError(
                    400,
                    "INVALID_REQUEST",
                    "Invalid journey switch request.",
                ) from error

            updated = service.switch(
                switch_match.group(1),
                owner_token,
                request.option_id,
                request.expected_version,
            )

            return _response(
                200,
                updated.model_dump(mode="json"),
            )

        if rescue_match is not None:
            if method != "GET":
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed.")
            journey_id = rescue_match.group(1)
            journey = service.get(journey_id, owner_token)
            plan = build_rescue_plan(journey, now=datetime.now(UTC))
            payload = asdict(plan)
            for opt in payload["options"]:
                if opt["departure_at"] is not None:
                    opt["departure_at"] = opt["departure_at"].isoformat()
                if opt["arrival_at"] is not None:
                    opt["arrival_at"] = opt["arrival_at"].isoformat()
            payload["risk_level"] = plan.risk_level.value
            return _response(200, payload)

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
                request = CreateJourneyRequest.model_validate(_parse_body(event))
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
                query = event.get("queryStringParameters") or {}

                if query.get("advance_replay") == "true":
                    journey = service.get(
                        journey_id,
                        owner_token,
                        advance_replay=True,
                    )
                else:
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
                    request = EndJourneyRequest.model_validate(_parse_body(event))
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

    except JourneyDataUnavailableError as exc:
        resp = _error_response(
            ApiError(
                503,
                "DATA_UNAVAILABLE",
                "Required journey data is unavailable.",
                retryable=True,
            ),
            request_id,
        )
        if exc.retry_after_seconds is not None:
            headers = dict(resp.get("headers") or {})
            headers["Retry-After"] = str(exc.retry_after_seconds)
            resp["headers"] = headers
        return resp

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


from dataclasses import asdict

from backend.railway.client import RailRadarClient
from backend.repositories.quota import DynamoQuotaRepository, QuotaPolicy
from backend.repositories.train_cache import DynamoTrainCacheRepository
from backend.services.dynamic_replay import (
    REPLAY_BASE_TIME,
    ReplayScenarioId,
    build_replay_steps,
    evaluate_replay_step,
)
from backend.services.railway_refresh import RailwayRefreshService
from backend.services.rescue_service import build_rescue_plan


def _load_railradar_api_key() -> str | None:
    secret_arn = os.environ.get("RAILRADAR_API_KEY_SECRET_ARN", "").strip()
    if not secret_arn:
        return None

    client = boto3.client("secretsmanager")
    response = client.get_secret_value(SecretId=secret_arn)
    secret_string = response.get("SecretString")
    if not isinstance(secret_string, str) or not secret_string.strip():
        return None

    raw = secret_string.strip()
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict):
            for key in ("api_key", "railradar_api_key", "RAILRADAR_API_KEY"):
                value = parsed.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return None

    return raw


def _build_refresh_service(
    dynamodb_resource: Any,
    now: datetime,
) -> RailwayRefreshService | None:
    train_cache_table = os.environ.get("TRAIN_CACHE_TABLE_NAME", "").strip()
    activity_table = os.environ.get("ACTIVITY_TABLE_NAME", "").strip()
    if not train_cache_table or not activity_table:
        return None

    try:
        api_key = _load_railradar_api_key()
    except (BotoCoreError, ClientError, ValueError):
        return None

    if not api_key:
        return None

    cache_repo = DynamoTrainCacheRepository(dynamodb_resource.Table(train_cache_table))
    period_start_raw = os.environ.get("RAILRADAR_QUOTA_PERIOD_START", "").strip()
    period_end_raw = os.environ.get("RAILRADAR_QUOTA_PERIOD_END", "").strip()
    if not period_start_raw or not period_end_raw:
        return None

    try:
        period_start = datetime.fromisoformat(period_start_raw)
        period_end = datetime.fromisoformat(period_end_raw)
        period_limit = int(
            os.environ.get("RAILRADAR_QUOTA_PERIOD_LIMIT", "500").strip()
        )
        minute_limit = int(os.environ.get("RAILRADAR_QUOTA_MINUTE_LIMIT", "30").strip())
        minimum_gap_ms = int(
            os.environ.get("RAILRADAR_QUOTA_MINIMUM_GAP_MS", "2100").strip()
        )
        quota_policy = QuotaPolicy(
            period_start=period_start,
            period_end=period_end,
            period_limit=period_limit,
            minute_limit=minute_limit,
            minimum_gap_ms=minimum_gap_ms,
        )
    except (ValueError, TypeError):
        return None
    quota_repo = DynamoQuotaRepository(
        dynamodb_client=boto3.client("dynamodb"),
        table_name=activity_table,
        policy=quota_policy,
    )
    railway_client = RailRadarClient(api_key=api_key)
    return RailwayRefreshService(
        client=railway_client,
        cache=cache_repo,
        quota=quota_repo,
    )


@lru_cache(maxsize=1)
def _build_service() -> JourneyService:
    table_name = os.environ["JOURNEY_TABLE_NAME"]

    dynamodb_resource = boto3.resource("dynamodb")
    table = dynamodb_resource.Table(table_name)

    repository = DynamoJourneyRepository(table)

    fixture_path = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "scenarios"
        / "journey_normal.json"
    )

    replay_resolver = ReplayJourneyResolver(
        fixture_path=fixture_path,
        enabled=(
            os.environ.get(
                "FOGMODE_REPLAY_ENABLED",
                "false",
            ).lower()
            == "true"
        ),
    )

    live_requested = os.environ.get("FOGMODE_LIVE_ENABLED", "false").lower() == "true"
    refresh_service = (
        _build_refresh_service(dynamodb_resource, datetime.now(UTC))
        if live_requested
        else None
    )
    resolver = CompositeJourneyResolver(
        replay_resolver=replay_resolver,
        refresh_service=refresh_service,
        live_enabled=live_requested and refresh_service is not None,
    )

    service = JourneyService(
        repository=repository,
        resolver=resolver,
    )

    activity_table_name = os.environ.get("ACTIVITY_TABLE_NAME")

    if activity_table_name:
        service.activity_table = dynamodb_resource.Table(activity_table_name)

    return service


def lambda_handler(
    event: dict[str, Any],
    context: Any,
) -> dict[str, Any]:
    return handle_request(
        event,
        _build_service(),
    )
