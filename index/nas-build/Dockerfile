FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    OMP_NUM_THREADS=2

RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libjpeg62-turbo zlib1g \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir transformers==5.27.1 pillow==12.1.0 pillow-heif==1.1.0 numpy==2.5.5 sqlite-vec==0.1.7

WORKDIR /app
COPY bench.py /app/bench.py
COPY index_new.py /app/index_new.py

CMD ["python", "/app/bench.py"]
