# One Dockerfile for all three services. Build from the apps/ folder:
#   docker build -f apps/Dockerfile --build-arg SERVICE=catalog -t sre-shop/catalog apps
# Multi-stage: dependencies are built in a full image, the runtime image stays small.
ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim AS build
ARG SERVICE
WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY ${SERVICE}/requirements.txt requirements.txt
COPY shopcommon /build/shopcommon
RUN python -m venv /venv \
 && /venv/bin/pip install -r requirements.txt \
 && /venv/bin/pip install /build/shopcommon

FROM python:${PYTHON_VERSION}-slim AS runtime
ARG SERVICE
ARG APP_VERSION=dev
ENV PATH=/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_VERSION=${APP_VERSION} \
    PORT=8080
# Non-root user: a container escape then lands as an unprivileged user.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /srv
COPY --from=build /venv /venv
COPY ${SERVICE}/app ./app
USER 10001
EXPOSE 8080
# exec form: uvicorn is PID 1 and receives SIGTERM directly for graceful shutdown.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --timeout-graceful-shutdown 20"]
