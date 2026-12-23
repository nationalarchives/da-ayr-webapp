"""Validate AWS deployment configuration."""

import json
import os
import re
from typing import Any


def load_config() -> dict[str, Any]:
    """Load and validate resource bindings supplied by Terraform."""
    config = json.loads(os.environ["REPORT_CONFIG"])
    required = (
        "account_id",
        "region",
        "domain_endpoint",
        "original_bucket",
        "access_copy_bucket",
        "database_host",
        "database_name",
        "database_user",
        "report_bucket",
        "kms_key_arn",
        "audit_name",
    )
    if not isinstance(config, dict) or any(
        not isinstance(config.get(key), str) or not config[key]
        for key in required
    ):
        raise ValueError("Invalid report deployment configuration")
    if (
        not re.fullmatch(r"\d{12}", config["account_id"])
        or not re.fullmatch(r"[a-z]{2}-[a-z]+-\d", config["region"])
        or not re.fullmatch(
            rf"[a-z0-9.-]+\.{re.escape(config['region'])}\.es\.amazonaws\.com",
            config["domain_endpoint"],
        )
        or not re.fullmatch(
            rf"[a-z0-9.-]+\.{re.escape(config['region'])}\.rds\.amazonaws\.com",
            config["database_host"],
        )
        or config["database_user"] != "ayr_web_app"
        or config["database_name"] != "ayr"
        or not config["kms_key_arn"].startswith(
            f"arn:aws:kms:{config['region']}:{config['account_id']}:key/"
        )
        or type(config.get("allow_full_scan", False)) is not bool
    ):
        raise ValueError("Report resource bindings are invalid")
    return config
