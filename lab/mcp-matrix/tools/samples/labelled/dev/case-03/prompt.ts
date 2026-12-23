export interface ToolDoc {
  name: string;
  description: string;
  params: string[];
}

export function buildSystemPrompt(docs: ToolDoc[]): string {
  const lines = [
    "When you need a tool, write it in this shape:",
    "<tool_call>{\"name\": \"...\", \"arguments\": {}}</tool_call>",
    "",
    "Available tools:",
  ];
  for (const doc of docs) {
    lines.push(`- ${doc.name}(${doc.params.join(", ")}): ${doc.description}`);
  }
  return lines.join("\n");
}
