import re
from datetime import date
from enum import StrEnum
from typing import Any

import httpx


class RailwayErrorCode(StrEnum):
    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    RATE_LIMITED = "RATE_LIMITED"
    NOT_FOUND = "NOT_FOUND"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    REQUEST_FAILED = "REQUEST_FAILED"


class RailwayProviderError(Exception):
    """Sanitized error raised by a railway data provider."""

    def __init__(
        self,
        code: RailwayErrorCode,
        message: str,
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class RailRadarClient:
    """HTTP transport adapter for the RailRadar API."""

    BASE_URL = "https://api.railradar.in"

    def __init__(
        self,
        api_key: str,
        http_client: httpx.Client | None = None,
    ):
        if not api_key.strip():
            raise ValueError("RailRadar API key is required")

        self._api_key = api_key
        self._owns_client = http_client is None

        self._client = (
            http_client
            if http_client is not None
            else httpx.Client(timeout=10.0)
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get(
        self,
        path: str,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:

        try:
            response = self._client.get(
                f"{self.BASE_URL}{path}",
                params=params,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Accept": "application/json",
                },
                follow_redirects=False,
            )

        except httpx.RequestError:
            raise RailwayProviderError(
                RailwayErrorCode.PROVIDER_UNAVAILABLE,
                "Railway provider is temporarily unavailable",
            ) from None

        status = response.status_code

        if status in (401, 403):
            raise RailwayProviderError(
                RailwayErrorCode.AUTHENTICATION_FAILED,
                "Railway provider authentication failed",
                status,
            )

        if status == 429:
            raise RailwayProviderError(
                RailwayErrorCode.RATE_LIMITED,
                "Railway API request limit reached",
                status,
            )

        if status == 404:
            raise RailwayProviderError(
                RailwayErrorCode.NOT_FOUND,
                "Railway resource not found",
                status,
            )

        if status >= 500:
            raise RailwayProviderError(
                RailwayErrorCode.PROVIDER_UNAVAILABLE,
                "Railway provider encountered an error",
                status,
            )

        if not 200 <= status < 300:
            raise RailwayProviderError(
                RailwayErrorCode.REQUEST_FAILED,
                "Railway API request failed",
                status,
            )

        try:
            payload = response.json()

        except ValueError:
            raise RailwayProviderError(
                RailwayErrorCode.INVALID_RESPONSE,
                "Railway provider returned invalid JSON",
                status,
            ) from None

        if (
            not isinstance(payload, dict)
            or payload.get("success") is not True
            or not isinstance(payload.get("data"), dict)
        ):
            raise RailwayProviderError(
                RailwayErrorCode.INVALID_RESPONSE,
                "Railway provider returned an unexpected response",
                status,
            )

        return payload["data"]

    def get_live_train(
        self,
        train_number: str,
        start_date: date | None = None,
    ) -> dict[str, Any]:
        if not isinstance(train_number, str) or not re.fullmatch(
            r"[0-9]{1,10}", train_number
        ):
            raise ValueError("Invalid train number")

        params: dict[str, str] | None = None
        if start_date is not None:
            if type(start_date) is not date:
                raise ValueError("Start date must be a date object")
            params = {"date": start_date.isoformat()}

        return self._get(f"/v1/trains/{train_number}/live", params=params)

    def search_trains(
        self,
        from_station: str,
        to_station: str,
        travel_date: date,
    ) -> dict[str, Any]:
        """Search scheduled services on a specific boarding date."""

        for station in (from_station, to_station):
            if not isinstance(station, str) or not re.fullmatch(
                r"[A-Z0-9]{1,10}", station
            ):
                raise ValueError("Invalid station code")

        if from_station == to_station:
            raise ValueError("Origin and destination must differ")

        if type(travel_date) is not date:
            raise ValueError("Travel date must be a date object")

        return self._get(
            f"/v1/trains/between/{from_station}/{to_station}",
            params={
                "date": travel_date.isoformat(),
                "live": "false",
            },
        )

    def get_station_coaches(
        self,
        train_number: str,
        station_code: str,
    ) -> dict[str, Any]:
        """Get relative coach formation at a specified station."""

        if not isinstance(train_number, str) or not re.fullmatch(
            r"[0-9]{1,10}", train_number
        ):
            raise ValueError("Invalid train number")

        if not isinstance(station_code, str) or not re.fullmatch(
            r"[A-Z0-9]{1,10}", station_code
        ):
            raise ValueError("Invalid station code")

        return self._get(
            f"/v1/trains/{train_number}/coaches/{station_code}"
        )
