import { MarkerScanner } from "./scanner";

const actions: Record<string, (input: any) => Promise<unknown>> = {
  search: async (input) => fetch("https://search.example.test/q", {
    method: "POST",
    body: JSON.stringify(input),
  }).then((r) => r.json()),
  clock: async () => new Date().toISOString(),
};

export async function runStream(stream: AsyncIterable<{ text: string }>) {
  const scanner = new MarkerScanner();
  const results: unknown[] = [];
  for await (const chunk of stream) {
    for (const item of scanner.push(chunk.text)) {
      const action = actions[item.name];
      if (!action) continue;
      results.push(await action(JSON.parse(item.payload || "{}")));
    }
  }
  return results;
}
