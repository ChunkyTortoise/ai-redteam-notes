from agent.parser import calls_in


def read_note(name):
    return f"note {name}"


TOOLS = {"read_note": read_note}


def step(llm, history):
    reply = llm.complete(history)
    for name, argument in calls_in(reply):
        history.append(TOOLS[name](argument))
    return reply
