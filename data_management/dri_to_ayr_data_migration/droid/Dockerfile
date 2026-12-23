FROM public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7

ARG DROID_VERSION=6.9.13

# DROID's own release doesn't refresh these on its own schedule, so we
# override the vulnerable JARs after unpacking.
ARG DROID_JAR_PATCHES="\
io.netty:netty-codec:4.2.22.Final \
io.netty:netty-codec-http:4.2.22.Final \
io.netty:netty-codec-http2:4.2.22.Final \
io.netty:netty-handler:4.2.22.Final \
org.apache.httpcomponents.core5:httpcore5:5.5.1 \
org.apache.httpcomponents.core5:httpcore5-h2:5.5.1 \
org.apache.httpcomponents.client5:httpclient5:5.7 \
org.apache.logging.log4j:log4j-api:2.26.1 \
com.fasterxml.jackson.core:jackson-core:2.23.1 \
com.fasterxml.jackson.core:jackson-databind:2.23.1 \
org.bouncycastle:bcprov-jdk15to18:1.87 \
org.bouncycastle:bcprov-jdk15on:1.87:bcprov-jdk18on \
org.springframework:spring-aop:7.1.1 \
org.springframework:spring-beans:7.1.1 \
org.springframework:spring-context:7.1.1 \
org.springframework:spring-core:7.1.1 \
org.springframework:spring-expression:7.1.1 \
org.eclipse.angus:angus-mail:2.0.5 \
org.apache.cxf:cxf-core:4.2.5 \
org.apache.cxf:cxf-rt-bindings-soap:4.2.5 \
org.apache.cxf:cxf-rt-bindings-xml:4.2.5 \
org.apache.cxf:cxf-rt-databinding-jaxb:4.2.5 \
org.apache.cxf:cxf-rt-frontend-jaxws:4.2.5 \
org.apache.cxf:cxf-rt-frontend-simple:4.2.5 \
org.apache.cxf:cxf-rt-transports-http:4.2.5 \
org.apache.cxf:cxf-rt-ws-addr:4.2.5 \
org.apache.cxf:cxf-rt-ws-policy:4.2.5 \
com.github.junrar:junrar:8.1.2 \
"

# Install Java for DROID, plus the tools needed to unpack and patch it.
# Patch all base-image packages, then install new ones from latest release since
# the base AWS Lambda image can have packages with known vulnerabilities
# with fixes only available in the latest release
RUN dnf upgrade --refresh -y --releasever=latest && \
    dnf install -y --releasever=latest \
      alsa-lib \
      curl-minimal \
      libcurl-minimal \
      openssl-fips-provider-latest \
      openssl-snapsafe-libs \
      findutils \
      java-21-amazon-corretto-headless \
      unzip && \
    dnf clean all && \
    rm -rf /var/cache/dnf

# Download and unpack the DROID binary distribution from GitHub releases.
RUN mkdir -p /opt/droid && \
    curl -fsSL -o /tmp/droid.zip \
      "https://github.com/digital-preservation/droid/releases/download/${DROID_VERSION}/droid-binary-${DROID_VERSION}-bin.zip" && \
    unzip -q /tmp/droid.zip -d /opt/droid && \
    rm -f /tmp/droid.zip

# Patch vulnerable dependencies while retaining the original filenames
# referenced by DROID's executable JAR manifest.
RUN set -eu; \
    for entry in $DROID_JAR_PATCHES; do \
      group_id=$(echo "$entry" | cut -d: -f1); \
      artifact_id=$(echo "$entry" | cut -d: -f2); \
      new_version=$(echo "$entry" | cut -d: -f3); \
      replacement_artifact=$(echo "$entry" | cut -d: -f4); \
      if [ -z "$replacement_artifact" ]; then \
        replacement_artifact="$artifact_id"; \
      fi; \
      group_path=$(echo "$group_id" | tr '.' '/'); \
      existing_jar=$(find /opt/droid/lib \
        -maxdepth 1 \
        -type f \
        -name "${artifact_id}-[0-9]*.jar" \
        -print \
        -quit); \
      if [ -z "$existing_jar" ]; then \
        echo "Could not find existing DROID JAR for ${artifact_id}" >&2; \
        exit 1; \
      fi; \
      original_name=$(basename "$existing_jar"); \
      patched_jar="/opt/droid/lib/${replacement_artifact}-${new_version}.jar"; \
      if [ "$existing_jar" = "$patched_jar" ]; then \
        echo "JAR already patched before this step: ${existing_jar}" >&2; \
        exit 1; \
      fi; \
      echo "Replacing ${original_name} with $(basename "$patched_jar")"; \
      curl -fsSL -o "$patched_jar" \
        "https://repo1.maven.org/maven2/${group_path}/${replacement_artifact}/${new_version}/${replacement_artifact}-${new_version}.jar"; \
      rm -f "$existing_jar"; \
      ln -s "$(basename "$patched_jar")" \
        "/opt/droid/lib/$original_name"; \
    done

RUN rm -f /usr/local/bin/aws-lambda-rie

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

# Copy Lambda handler
COPY handler.py ${LAMBDA_TASK_ROOT}/handler.py

RUN chmod +x /opt/droid/droid.sh

ENV DROID_COMMAND=/opt/droid/droid.sh
ENV DROID_VERSION=${DROID_VERSION}
ENV DROID_TIMEOUT_SECONDS=120

# Fail the image build if Java or DROID cannot start.
RUN test -x "${DROID_COMMAND}" && \
    java -version && \
    HOME=/tmp "${DROID_COMMAND}" --help >/dev/null

CMD ["handler.lambda_handler"]
