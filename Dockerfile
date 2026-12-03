FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY sage.py sage.html ./
RUN mkdir -p /app/data && chown -R 10001:10001 /app/data

USER 10001
CMD ["python", "sage.py"]
