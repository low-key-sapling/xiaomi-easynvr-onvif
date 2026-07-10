FROM python:3.12-alpine

ARG HTTP_PROXY
ARG HTTPS_PROXY

RUN apk add --no-cache ffmpeg
RUN python -m pip install --no-cache-dir cryptography

WORKDIR /app
COPY app/ ./
