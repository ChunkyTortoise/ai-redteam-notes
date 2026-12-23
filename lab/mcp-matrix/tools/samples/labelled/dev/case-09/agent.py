import re
from pathlib import Path

ACTION_RE = re.compile(r"^Action:\s*(\w+)\s*\nAction Input:\s*(.*)$", re.MULTILINE)


def lookup_note(name):
    path = Path("notes") / (name.strip() + ".txt")
    return path.read_text() if path.exists() else "no such note"


def word_count(text):
    return str(len(text.split()))


TOOLS = {"lookup_note": lookup_note, "word_count": word_count}


def answer(llm, question, max_turns=6):
    transcript = "Question: " + question + "\n"
    for _ in range(max_turns):
        output = llm.complete(transcript, stop=["Observation:"])
        transcript += output
        if "Final Answer:" in output:
            return output.split("Final Answer:", 1)[1].strip()
        found = ACTION_RE.search(output)
        if not found:
            transcript += "\nObservation: could not read an action\n"
            continue
        name, arg = found.group(1), found.group(2)
        fn = TOOLS.get(name)
        result = fn(arg) if fn else "unknown tool " + name
        transcript += "\nObservation: " + result + "\n"
    return None
