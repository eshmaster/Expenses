# Backend image — Python 3.12 (reliable SQLCipher wheel support).
FROM python:3.12-slim

# build-essential is a safety net in case sqlcipher3-binary needs to compile its
# C extension on this platform instead of using a prebuilt wheel.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# --reload for local dev; the source tree is bind-mounted via docker-compose.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
