# Consolidated record availability report

The report compares database file records with the OpenSearch index and
original and access-copy object listings. It does not download source objects.
It is separate from the legacy per-file report.

The task writes `runs/<run-id>/counts.csv` and `summary.json`, uploading the
summary last as a completion marker. Counts in different dimensions overlap
and must not be added together. Renderability is an estimate: an existing
object does not prove it will render. IDs, names, collection references,
indexed text and per-record errors are not exported. Restrict access: even
small aggregate counts can disclose information.

## Run and inspect

Use a quiet window after ingestion, indexing, conversion and deletion have
caught up: the database, index and object inventories are not a coordinated
snapshot. Start with one representative consignment and measure database and
OpenSearch load, duration, task memory and scratch space before a full scan.
Long repeatable-read transactions can delay PostgreSQL cleanup.

As an approved operator, check for active tasks first; the launcher does not
prevent overlapping runs:

```sh
aws ecs list-tasks --cluster '<cluster-arn>' --desired-status RUNNING
aws lambda invoke --function-name '<function-name>' \
  --cli-binary-format raw-in-base64-out \
  --payload '{"consignment":"TDR-example"}' response.json
```

Inspect the Lambda `FunctionError` and response for the `run_id` and `task_arn`.
After explicitly enabling `allow_full_scan`, use `{}` as the payload for a
full scan. Launch success is not report success.
An unknown consignment fails the task rather than producing an empty report.
Use `aws ecs describe-tasks --cluster '<cluster-arn>' --tasks '<task-arn>'` to
inspect task status and container exit code, and inspect the output `log_group`
in CloudWatch on failure. Stop a stuck run with `aws ecs stop-task --cluster
'<cluster-arn>' --task '<task-arn>'`. A failed run cannot resume.

As an approved reader, check both objects after the task exits successfully:

```sh
aws s3 ls 's3://<report-bucket>/runs/<run-id>/'
aws s3 cp 's3://<report-bucket>/runs/<run-id>/summary.json' .
aws s3 cp 's3://<report-bucket>/runs/<run-id>/counts.csv' .
```

Use the `cluster_arn`, `function_name`, `log_group`, `report_bucket` and role
ARNs from `terraform output -json consolidated_record_report` in the
application Terraform stack. Assume the appropriate role before running
operator or reader commands. For example:

```ini
[profile report-operator]
role_arn = <operator-role-arn>
source_profile = <approved-source-profile>
region = eu-west-2
```

Set `AWS_PROFILE=report-operator` for operator commands and use an equivalent
profile with the reader role for downloads. Protect downloaded copies
separately; S3 lifecycle does not remove them. Incomplete runs may leave a CSV
without a summary; never combine files from different runs.

The task has 2 GiB memory and default 20 GiB ephemeral storage shared with its
image and runtime. An OpenSearch batch of 25 is not a memory bound: documents
can contain large indexed text. Capacity can be changed in a new task
definition, subject to Fargate CPU/memory constraints, not for an already
running task. Update Terraform and the launcher's task-definition reference;
console-only changes are not durable. No production-scale capacity test has
been performed. Monitor long runs and stop them if stuck.

Before production, verify deployed proxy access and grants, OpenSearch mapping,
report access and lifecycle, and that source-object reads/decrypt, database
writes, unapproved reads and invocations, and task overrides are denied.

## Local test

From the webapp repository root, run:

```sh
make test-consolidated-report
```

The target runs all report unit and integration tests, including any new tests
added under `tests/`. CI runs the same target on pull requests and merge
queues. The suite uses synthetic data and local Postgres, OpenSearch and RustFS. It
does not validate deployed AWS IAM, proxy authentication, AWS TLS, bucket
policy, KMS or production capacity. It uses isolated, disposable report
services in `docker-compose.test.yml`, not the shared test database.

## Dependencies and certificates

The report uses the repository's shared `format_policy.py` at image build time.
The image records that revision, but it does not guarantee that the deployed
indexer and converter use the same revision.
The image also updates OS packages during the build, so rebuilding the same
revision can produce different packages. Scan each image before deployment.

The report and its tests have separate hashed dependency locks. To update
them, use Python 3.14 with `pip-tools==7.5.2` and a compatible pip such as
`pip==25.2`, then run:

```sh
cd data_management/consolidated_record_report/consolidated_record_report
pip-compile --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host --output-file requirements.txt requirements.in
cd ../tests
pip-compile --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host --output-file requirements.txt requirements.in
```

Update the direct pins in the `.in` files as needed, review the lock changes
and run the local suite and image build. The test lock is constrained by the
runtime lock, so regenerate it after changing the latter.

The image verifies the checksum of AWS's regional RDS CA bundle; PostgreSQL
connections verify the server certificate and hostname. Monitor AWS RDS CA
rotation notices and update the bundle checksum deliberately when AWS changes
the published bundle. A changed bundle fails the image build until reviewed.
