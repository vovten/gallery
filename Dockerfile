FROM python:3.12-slim

LABEL maintainer="Vladimir Aleshkov"
LABEL description="Photo gallery with scanning, thumbnails and lightbox"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=80 \
    PHOTO_DB=/data/gallery.db \
    PHOTO_CACHE=/cache

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pillow==11.1.0 pillow-heif==0.21.0

WORKDIR /app
COPY app.py /app/app.py
COPY auth.py /app/auth.py
COPY static /app/static

RUN mkdir -p /data /cache

VOLUME ["/data", "/cache"]
EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:80/health',timeout=3).status==200 else 1)"

CMD ["python3", "/app/app.py"]
