FROM python:3.13-alpine

RUN mkdir /data && chown 1000:1000 /data
COPY app /app

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD wget -qO- http://127.0.0.1:8000/health || exit 1
CMD ["python", "/app/server.py"]
