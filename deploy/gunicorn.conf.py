import os
from pathlib import Path

pythonpath = str(Path(__file__).resolve().parents[1] / "backend")
bind = os.environ.get("GUNICORN_BIND", "127.0.0.1:8085")
workers = 1
worker_class = "gthread"
threads = 4
timeout = 30
graceful_timeout = 25
max_requests = 2000
max_requests_jitter = 200
worker_tmp_dir = os.environ.get("RUNTIME_DIRECTORY")
control_socket_disable = True
accesslog = os.environ.get("GUNICORN_ACCESS_LOG")
errorlog = "-"
