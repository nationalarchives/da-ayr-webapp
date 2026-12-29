"""Entrypoint for one Fargate report run."""

import argparse
import logging

from consolidated_record_report.aws import report_runner
from consolidated_record_report.aws.entrypoint_errors import error_category
from consolidated_record_report.core.report_config import parse_scope


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--consignment", default="")
    args = parser.parse_args()
    event = {"run_id": args.run_id, "consignment": args.consignment}
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)
    try:
        parse_scope(event)
        logger.info("Record report started run_id=%s", args.run_id)
        report_runner.run_aws_report(event)
        logger.info("Record report completed run_id=%s", args.run_id)
    except Exception as error:
        logger.error(
            "Record report failed run_id=%s category=%s; completion marker required",
            args.run_id,
            error_category(error),
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
