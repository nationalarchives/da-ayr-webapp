FROM python:3.14.11-slim@sha256:f3d1b3b11fed1a3d1fc88077167677b3114ae18b002b46649edb6ea67b7a756f

WORKDIR /app

RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

ENTRYPOINT ["python", "-u", "main.py"]
