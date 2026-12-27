# Factory Status
FROM python:3.12-slim

# данные сборки, значения подставляет CI
ARG APP_VERSION=dev
ARG APP_COMMIT=local
ARG BUILD_DATE=unknown
ARG BUILD_PIPELINE=local

# конфигурация по умолчанию
ENV APP_VERSION=${APP_VERSION} \
    APP_COMMIT=${APP_COMMIT} \
    APP_PORT=5000 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# приложение и данные сборки
COPY app.py .
RUN printf '{"version":"%s","commit":"%s","build_date":"%s","pipeline":"%s"}\n' \
      "${APP_VERSION}" "${APP_COMMIT}" "${BUILD_DATE}" "${BUILD_PIPELINE}" > /app/build-info.json

# непривилегированный пользователь nobody
USER 65534:65534

EXPOSE 5000

# health-check, контейнер должен стать healthy
# порт берём из APP_PORT (ENV), чтобы health-check работал при смене порта
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('APP_PORT', '5000') + '/health', timeout=2)"

CMD ["python", "app.py"]
