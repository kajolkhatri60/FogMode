"""Validate durable notification behavior across worker instances."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import boto3
from moto import mock_aws

from backend.models.assessment import RiskLevel
from backend.models.dashboard import JourneyResponse, PublishStatus
from backend.services.monitor_alerts import PersistentMonitorAlerts


def test_alert_deduplication_survives_new_lambda_instance():
    with mock_aws():
        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-southeast-2",
        )

        table = dynamodb.create_table(
            TableName="fogmode-alert-integration-test",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

        sns = MagicMock()

        config = {
            "activity_table": table,
            "sns_client": sns,
            "topic_arn": ("arn:aws:sns:ap-southeast-2:123456789012:fogmode"),
        }

        now = datetime(2026, 12, 18, 5, 0, tzinfo=UTC)

        previous = JourneyResponse.model_validate_json(
            Path("data/scenarios/journey_normal.json").read_text()
        )

        assessment = previous.assessment.model_copy(
            update={"risk_level": RiskLevel.HIGH_RISK}
        )

        updated = previous.model_copy(
            update={
                "version": previous.version + 1,
                "assessment": assessment,
                "updated_at": now,
                "latest_alert": None,
            }
        )

        first_worker = PersistentMonitorAlerts(**config)

        staged = first_worker.stage(previous, updated, now)

        assert staged.latest_alert is not None
        assert staged.latest_alert.publish_status == PublishStatus.PENDING

        assert first_worker.dispatch(staged, now) == PublishStatus.PUBLISHED

        second_worker = PersistentMonitorAlerts(**config)

        assert second_worker.dispatch(staged, now) == PublishStatus.PUBLISHED

        assert sns.publish.call_count == 1
        assert table.scan()["Count"] == 1

        published = staged.model_copy(
            update={
                "latest_alert": staged.latest_alert.model_copy(
                    update={"publish_status": PublishStatus.PUBLISHED}
                )
            }
        )

        next_evaluation = published.model_copy(
            update={"version": published.version + 1}
        )

        unchanged = second_worker.stage(
            published,
            next_evaluation,
            now,
        )

        assert unchanged.latest_alert == published.latest_alert
        assert sns.publish.call_count == 1
