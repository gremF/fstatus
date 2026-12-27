#!/usr/bin/env python3
# ==============================================================================
# Factory Status
# зависимостей нет, pip не нужен, образ собирается kaniko
# эндпоинты: / (данные сервиса), /health (доступность), /metrics (собственная метрика в формате Prometheus)
# конфигурация только через переменные окружения (APP_ENV, APP_VERSION, APP_COMMIT, APP_PORT), передаются снаружи при запуске контейнера.
# секретов в приложении нет.
# ==============================================================================

import json
import os
import signal
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# конфигурация
SERVICE_NAME = "factory-status"
APP_ENV = os.environ.get("APP_ENV", "dev")
APP_VERSION = os.environ.get("APP_VERSION", "dev")
APP_COMMIT = os.environ.get("APP_COMMIT", "local")
APP_PORT = int(os.environ.get("APP_PORT", "5000"))
HOSTNAME = socket.gethostname()

# данные сборки: build-info.json создаётся в образе при сборке
BUILD_INFO = {"version": APP_VERSION, "commit": APP_COMMIT}
try:
    _info_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build-info.json")
    with open(_info_path, encoding="utf-8") as f:
        BUILD_INFO.update(json.load(f))
except (OSError, ValueError):
    pass  # локальный запуск без файла, принимаем значения из ENV


# экранирование значений label для Prometheus
def _escape(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


# счётчик запросов (собственная метрика)
_counter_lock = threading.Lock()
_request_counts = {"/": 0, "/health": 0, "/metrics": 0, "other": 0}


def count_request(path):
    key = path if path in _request_counts else "other"
    with _counter_lock:
        _request_counts[key] += 1


def render_metrics():
    with _counter_lock:
        counts = dict(_request_counts)
    lines = [
        "# HELP factory_status_http_requests_total Всего HTTP-запросов по путям.",
        "# TYPE factory_status_http_requests_total counter",
    ]
    for path, value in counts.items():
        lines.append(f'factory_status_http_requests_total{{path="{_escape(path)}"}} {value}')
    lines += [
        "# HELP factory_status_build_info Версия, commit и окружение сборки.",
        "# TYPE factory_status_build_info gauge",
        f'factory_status_build_info{{version="{_escape(BUILD_INFO.get("version", APP_VERSION))}",'
        f'commit="{_escape(BUILD_INFO.get("commit", APP_COMMIT))}",env="{_escape(APP_ENV)}"}} 1',
    ]
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    server_version = "FactoryStatus"
    sys_version = ""
    timeout = 30  # разрываем соединения

    def _send(self, code, body, content_type="text/plain; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        count_request(path)
        if path == "/":
            # данные сервиса: имя сервиса, окружение, версия/commit, hostname контейнера
            body = (
                f"service: {SERVICE_NAME}\n"
                f"env: {APP_ENV}\n"
                f"version: {BUILD_INFO.get('version', APP_VERSION)} ({BUILD_INFO.get('commit', APP_COMMIT)})\n"
                f"host: {HOSTNAME}\n"
            )
            self._send(200, body)
        elif path == "/health":
            # успешный HTTP-ответ для CI и health-check
            self._send(200, "ok\n")
        elif path == "/metrics":
            # формат Prometheus
            self._send(200, render_metrics(), "text/plain; version=0.0.4; charset=utf-8")
        else:
            self._send(404, "not found\n")

    def log_message(self, fmt, *args):
        # логи в stdout, отобржаются в docker logs
        sys.stdout.write("%s %s\n" % (self.address_string(), fmt % args))


def main():
    server = ThreadingHTTPServer(("0.0.0.0", APP_PORT), Handler)
    server.daemon_threads = True

    # корректное завершение по SIGTERM/SIGINT (docker stop)
    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    print(f"{SERVICE_NAME} listening on 0.0.0.0:{APP_PORT} env={APP_ENV}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
