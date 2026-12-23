import json
from dataclasses import dataclass
from statistics import mean

PROMPT = "Rate the essay. Reply with JSON: {\"score\": 1-5, \"summary\": str}."


@dataclass
class Grade:
    essay_id: str
    score: int
    summary: str


def parse_grade(essay_id, raw):
    start = raw.find("{")
    end = raw.rfind("}")
    data = json.loads(raw[start : end + 1])
    score = max(1, min(5, int(data["score"])))
    return Grade(essay_id, score, str(data.get("summary", ""))[:500])


def grade_all(model, essays, table):
    grades = []
    for essay_id, body in essays:
        raw = model.generate(PROMPT + "\n\n" + body)
        try:
            grade = parse_grade(essay_id, raw)
        except (ValueError, KeyError):
            continue
        table.insert(grade.essay_id, grade.score, grade.summary)
        grades.append(grade)
    return mean(g.score for g in grades) if grades else 0.0
