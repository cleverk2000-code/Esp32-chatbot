FROM python:3.13-alpine
RUN apk add --no-cache openssl && pip install --no-cache-dir "aiohttp>=3.13.4,<4"
WORKDIR /opt/manager
COPY server.py index.html ./
CMD ["python","-u","server.py"]
