from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    return request.headers.get("X-Real-IP") or request.META.get("REMOTE_ADDR", "")
