interface Sections {
  thinking: string;
  answer: string;
}

function section(text: string, tag: string): string {
  const open = `<${tag}>`;
  const from = text.indexOf(open);
  if (from === -1) return "";
  const to = text.indexOf(`</${tag}>`, from);
  return text.slice(from + open.length, to === -1 ? undefined : to).trim();
}

export function split(text: string): Sections {
  return {
    thinking: section(text, "thinking"),
    answer: section(text, "answer") || text,
  };
}

export async function show(
  model: { complete(q: string): Promise<string> },
  question: string,
  root: HTMLElement,
): Promise<void> {
  const parts = split(await model.complete(question));
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "Reasoning";
  details.append(summary, parts.thinking);
  const answer = document.createElement("p");
  answer.textContent = parts.answer;
  root.replaceChildren(details, answer);
}
