from parsing import extract_requests


class Toolbox:
    def __init__(self, store):
        self.store = store

    def tool_get(self, key):
        return self.store.get(key, "")

    def tool_put(self, key, value):
        self.store[key] = value
        return "saved"


def step(client, toolbox, history):
    reply = client.chat(history)
    history.append({"role": "assistant", "content": reply})
    calls = extract_requests(reply)
    for name, args in calls:
        method = getattr(toolbox, "tool_" + name, None)
        if method is None:
            out = "no tool called " + name
        else:
            out = method(**args)
        history.append({"role": "user", "content": "result: " + str(out)})
    return bool(calls)
