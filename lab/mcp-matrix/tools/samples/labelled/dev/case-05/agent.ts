import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();

async function execute(name: string, input: any): Promise<string> {
  switch (name) {
    case "get_order":
      return JSON.stringify({ id: input.id, state: "shipped" });
    case "cancel_order":
      return `cancelled ${input.id}`;
    default:
      return "unknown tool";
  }
}

export async function run(messages: any[], tools: any[]): Promise<string> {
  while (true) {
    const res = await client.messages.create({
      model: "example-model",
      max_tokens: 1024,
      tools,
      messages,
    });
    messages.push({ role: "assistant", content: res.content });
    if (res.stop_reason !== "tool_use") {
      return res.content.map((b: any) => (b.type === "text" ? b.text : "")).join("");
    }
    const results = [];
    for (const block of res.content) {
      if (block.type !== "tool_use") continue;
      const content = await execute(block.name, block.input);
      results.push({ type: "tool_result", tool_use_id: block.id, content });
    }
    messages.push({ role: "user", content: results });
  }
}
