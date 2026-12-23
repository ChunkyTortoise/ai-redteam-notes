import ast

REGISTRY = {}


def tool(fn):
    REGISTRY[fn.__name__] = fn
    return fn


@tool
def convert(amount, factor=1.0):
    return amount * factor


@tool
def shout(text):
    return text.upper()


def run_reply(reply):
    results = []
    for line in reply.splitlines():
        line = line.strip()
        if not line.startswith("CALL "):
            continue
        node = ast.parse(line[5:], mode="eval").body
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        fn = REGISTRY.get(node.func.id)
        if fn is None:
            continue
        args = [ast.literal_eval(a) for a in node.args]
        kwargs = {k.arg: ast.literal_eval(k.value) for k in node.keywords}
        results.append(fn(*args, **kwargs))
    return results


def chat_once(model, prompt):
    return run_reply(model.generate(prompt))
