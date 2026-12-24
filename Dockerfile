FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=4190

WORKDIR /app
RUN pip install --no-cache-dir "yt-dlp[default]" deno
COPY HISTORY.md /app/
COPY src/ /app/src/
ADD --chmod=644 https://cdn.jsdelivr.net/npm/hls.js@1.5.20/dist/hls.min.js /app/src/public/hls.min.js

EXPOSE 4190
CMD ["python3", "src/server.py"]
