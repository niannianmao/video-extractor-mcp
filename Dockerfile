FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    DOWNLOAD_DIR=/app/downloads

WORKDIR /app

# 预装 ffmpeg（用于合并 B 站等音视频分离流）
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE ./
COPY app ./app
COPY assets ./assets
COPY run.py cli.py ./

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

RUN mkdir -p /app/downloads /app/cookies

EXPOSE 8000 8001

CMD ["video-extract-server"]
