FROM public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7

RUN dnf upgrade -y --releasever=latest && dnf clean all

ARG WEBAPP_POLICY_COMMIT
RUN test -n "$WEBAPP_POLICY_COMMIT"
ENV WEBAPP_POLICY_COMMIT=${WEBAPP_POLICY_COMMIT}

COPY data_management/consolidated_record_report/consolidated_record_report/requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY data_management/consolidated_record_report/consolidated_record_report/ ${LAMBDA_TASK_ROOT}/consolidated_record_report/
COPY format_policy.py ${LAMBDA_TASK_ROOT}/format_policy.py
ADD --checksum=sha256:17c557502061c4879b844fff983288a2fb07d520f4cf2a5de60f5cda800a4494 https://truststore.pki.rds.amazonaws.com/eu-west-2/eu-west-2-bundle.pem /app/rds-ca.pem

CMD ["consolidated_record_report.aws.lambda_function.lambda_handler"]
