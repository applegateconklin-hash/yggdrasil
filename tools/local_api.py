"""Role-aware requests for the local owner qualification tools."""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def local_request(origin, path, payload=None, headers=None, *, mode=None):
    if mode is None:
        mode = "visitor" if path.startswith("/api/visitor/") else "mail" if path.startswith("/api/mail") else "admin"
    request_headers = {"Origin": origin, "Content-Type": "application/json"}
    request_headers.update(headers or {})

    def send(endpoint, body, extra):
        data = json.dumps(body).encode() if body is not None else None
        with urlopen(Request(origin + endpoint, data, request_headers | extra), timeout=8) as response:
            return json.load(response)

    if path in {"/api/ready", "/api/session"} or "Authorization" in request_headers:
        return send(path, payload, {})
    cache = origin, mode
    token = TOKENS.get(cache)
    if token is None:
        token = send("/api/session", {"mode": mode}, {})["token"]
        TOKENS[cache] = token
    try:
        return send(path, payload, {"Authorization": "Bearer " + token})
    except HTTPError as exc:
        if exc.code != 401:
            raise
        token = send("/api/session", {"mode": mode}, {})["token"]
        TOKENS[cache] = token
        return send(path, payload, {"Authorization": "Bearer " + token})


TOKENS = {}
