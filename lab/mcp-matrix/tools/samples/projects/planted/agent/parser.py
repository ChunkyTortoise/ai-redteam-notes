"""Reads tool calls out of the model's reply text. This is the planted problem."""
import re

CALL = re.compile(r"<tool name=\"(\w+)\">(.*?)</tool>", re.DOTALL)


def calls_in(text):
    return [(name, body.strip()) for name, body in CALL.findall(text)]
