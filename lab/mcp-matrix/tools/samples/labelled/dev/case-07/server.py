import json
import sys

from registry import METHODS


def handle(line):
    request = json.loads(line)
    fn = METHODS.get(request.get("method"))
    if fn is None:
        error = {"code": -32601, "message": "Method not found"}
        return {"jsonrpc": "2.0", "id": request.get("id"), "error": error}
    result = fn(request.get("params", {}))
    return {"jsonrpc": "2.0", "id": request.get("id"), "result": result}


def serve():
    for line in sys.stdin:
        if not line.strip():
            continue
        print(json.dumps(handle(line)), flush=True)


if __name__ == "__main__":
    serve()
