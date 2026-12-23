METHODS = {}


def method(name):
    def wrap(fn):
        METHODS[name] = fn
        return fn

    return wrap


@method("math.add")
def add(params):
    return sum(params["values"])


@method("text.reverse")
def reverse(params):
    return params["text"][::-1]
