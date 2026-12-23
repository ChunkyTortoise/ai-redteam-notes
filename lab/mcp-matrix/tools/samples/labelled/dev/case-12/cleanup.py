import logging
import re

log = logging.getLogger(__name__)

BLOCK = re.compile(r"<(tool_call|function_call|invoke)\b[^>]*>.*?</\1>", re.DOTALL)
STRAY = re.compile(r"</?(tool_call|function_call|invoke|parameter)\b[^>]*>")


def scrub(text):
    without_blocks, removed = BLOCK.subn("", text)
    without_tags, stray = STRAY.subn("", without_blocks)
    if removed or stray:
        log.warning("removed %d blocks and %d tags", removed, stray)
    return without_tags.strip()


class SupportBot:
    def __init__(self, llm, outbox):
        self.llm = llm
        self.outbox = outbox

    def reply(self, ticket):
        draft = self.llm.complete(ticket.body)
        visible = scrub(draft)
        if not visible:
            visible = "An agent will follow up shortly."
        self.outbox.send(ticket.id, visible)
        return visible
