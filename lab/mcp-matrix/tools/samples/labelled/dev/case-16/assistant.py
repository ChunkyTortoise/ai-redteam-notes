import json
import re

FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class CalendarAssistant:
    def __init__(self, llm, calendar):
        self.llm = llm
        self.calendar = calendar
        self.handlers = {
            "list_events": self._list_events,
            "add_event": self._add_event,
        }

    async def _list_events(self, day):
        return await self.calendar.on(day)

    async def _add_event(self, day, title):
        await self.calendar.insert(day, title)
        return "added"

    async def turn(self, messages):
        response = await self.llm.create(messages=messages)
        content = response.choices[0].message.content or ""
        block = FENCE.search(content)
        if block is None:
            return content
        plan = json.loads(block.group(1))
        handler = self.handlers.get(plan.get("tool"))
        if handler is None:
            return content
        outcome = await handler(**plan.get("params", {}))
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": json.dumps(outcome)})
        return await self.turn(messages)
