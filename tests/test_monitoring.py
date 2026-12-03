"""Alarms page for real failures, not for the load balancer's own 503s during a deploy (A8)."""

import re

from test_threat_posture import TF, block


def _alb_alarm_thresholds() -> dict[str, int]:
    body = block(TF / "monitoring.tf", 'resource "aws_cloudwatch_metric_alarm" "alb_5xx"')
    return {name: int(value) for name, value in re.findall(r"^\s*(\w+)\s*=\s*\{[^}]*threshold\s*=\s*(\d+)", body, re.M)}


def test_one_error_from_the_api_or_console_alerts():
    assert _alb_alarm_thresholds()["target"] == 0


def test_a_single_load_balancer_503_does_not_alert():
    """The load balancer answers 503 while no task is healthy, as during a deploy; one of those is not an incident."""
    assert _alb_alarm_thresholds()["alb"] >= 5
