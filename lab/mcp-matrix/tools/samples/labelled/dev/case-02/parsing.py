import json

OPEN = "<tool_call>"
CLOSE = "</tool_call>"


def extract_requests(text):
    requests = []
    cursor = 0
    while True:
        start = text.find(OPEN, cursor)
        if start == -1:
            return requests
        end = text.find(CLOSE, start)
        if end == -1:
            return requests
        body = text[start + len(OPEN):end].strip()
        try:
            data = json.loads(body)
            requests.append((data["name"], data.get("arguments", {})))
        except (ValueError, KeyError):
            pass
        cursor = end + len(CLOSE)
