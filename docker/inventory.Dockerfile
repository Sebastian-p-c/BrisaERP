FROM docker.io/library/python:3.13-slim
WORKDIR /app
ENV BRISA_CONTAINER=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV BRISA_DATA=/data
RUN mkdir /data && chown 10001:10001 /data
COPY common.py inventory.py ./
USER 10001:10001
EXPOSE 8767
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8767/health', timeout=2).close()"]
CMD ["python", "inventory.py"]
