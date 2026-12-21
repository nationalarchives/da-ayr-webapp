"""Validate report requests independently of deployment."""

import re


def parse_scope(event: object) -> str:
    """Validate the invocation payload and return its optional consignment scope."""
    if not isinstance(event, dict) or set(event) - {"consignment", "run_id"}:
        raise ValueError("Unsupported report request")
    if "run_id" in event and (
        not isinstance(event["run_id"], str)
        or not re.fullmatch(r"[a-f0-9]{32}", event["run_id"])
    ):
        raise ValueError("Invalid report run ID")
    scope = event.get("consignment", "")
    if not isinstance(scope, str) or (
        scope and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", scope)
    ):
        raise ValueError("Invalid report scope")
    return scope
