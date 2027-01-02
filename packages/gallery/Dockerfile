FROM python:3.12-slim

LABEL maintainer="Vladimir Aleshkov"
LABEL description="Photo gallery with scanning, thumbnails and lightbox"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=80 \
    PHOTO_DB=/data/gallery.db \
    PHOTO_CACHE=/cache \
    STATIC_DIR=/app/web

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg i965-va-driver \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY src /app/src
COPY web /app/web

# Install the package itself so `python -m gallery` works from any directory.
# --no-deps: the two runtime dependencies are pinned below, no resolver surprises.
RUN pip install --no-cache-dir --no-deps . \
 && pip install --no-cache-dir pillow==11.1.0 pillow-heif==0.21.0 \
 && rm -rf /app/build /app/src/*.egg-info

RUN mkdir -p /data /cache

VOLUME ["/data", "/cache"]
EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:80/health',timeout=3).status==200 else 1)"

CMD ["python", "-m", "gallery"]
