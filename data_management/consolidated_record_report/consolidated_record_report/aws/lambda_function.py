"""Validate a report request and launch the isolated Fargate workload."""

import json
import logging
import os
from uuid import uuid4

import boto3

from consolidated_record_report.aws.entrypoint_errors import (
    TaskLaunchError,
    error_category,
)
from consolidated_record_report.core.report_config import (
    parse_scope,
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def lambda_handler(event: object, context: object) -> dict[str, str]:
    run_id = uuid4().hex
    try:
        if not isinstance(event, dict) or set(event) - {"consignment"}:
            raise ValueError("Unsupported report request")
        scope = parse_scope(event)
        config = json.loads(os.environ["REPORT_LAUNCH_CONFIG"])
        if not scope and config["allow_full_scan"] is not True:
            raise ValueError("Full scans require deployment approval")
        command = ["--run-id", run_id]
        if scope:
            command.extend(["--consignment", scope])
        client = boto3.client("ecs", region_name=config["region"])
        try:
            response = client.run_task(
                cluster=config["cluster"],
                taskDefinition=config["task_definition"],
                launchType="FARGATE",
                clientToken=run_id,
                networkConfiguration={
                    "awsvpcConfiguration": {
                        "subnets": config["subnets"],
                        "securityGroups": config["security_groups"],
                        "assignPublicIp": "DISABLED",
                    }
                },
                overrides={
                    "containerOverrides": [
                        {
                            "name": config["container_name"],
                            "command": command,
                        }
                    ]
                },
                startedBy=run_id,
            )
        finally:
            client.close()
        if response.get("failures") or len(response.get("tasks", [])) != 1:
            raise TaskLaunchError("Unable to start report task")
        task_arn = response["tasks"][0]["taskArn"]
        logger.info(
            "Record report launched run_id=%s task=%s", run_id, task_arn
        )
        return {"run_id": run_id, "task_arn": task_arn}
    except Exception as error:
        logger.error(
            "Record report launch failed run_id=%s category=%s",
            run_id,
            error_category(error),
        )
        raise RuntimeError("Record availability report launch failed") from None
