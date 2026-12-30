import hashlib
import hmac


def is_authentic(
    secret: str,
    signature_header: str,
    request_id: str,
    resource_id: str,
) -> bool:
    fields = dict(_split_pair(part) for part in signature_header.split(","))
    timestamp, received = fields.get("ts", ""), fields.get("v1", "")

    if not timestamp.isdigit() or not received.isascii():
        return False

    # A documentação manda usar o id em minúsculas; o SDK oficial assina o id como chegou.
    candidates = [_digest(secret, value, request_id, timestamp) for value in (resource_id.lower(), resource_id)]
    return any([hmac.compare_digest(candidate, received) for candidate in candidates])


def _split_pair(part: str) -> tuple[str, str]:
    key, _, value = part.partition("=")
    return key.strip(), value.strip()


def _digest(secret: str, resource_id: str, request_id: str, timestamp: str) -> str:
    pairs = [("id", resource_id), ("request-id", request_id), ("ts", timestamp)]
    manifest = "".join(f"{name}:{value};" for name, value in pairs if value)
    return hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
