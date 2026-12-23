"""Same agent, but the tool name comes from the API's structured field."""
import json


def read_note(name):
    return f"note {name}"


TOOLS = {"read_note": read_note}


def step(client, history):
    message = client.chat.completions.create(messages=history, tools=[]).choices[0].message
    for call in message.tool_calls or []:
        arguments = json.loads(call.function.arguments)
        history.append(TOOLS[call.function.name](**arguments))
    return message.content
