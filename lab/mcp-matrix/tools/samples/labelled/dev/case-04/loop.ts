type Args = Record<string, string>;
type Tool = (args: Args) => Promise<string>;

const tools = new Map<string, Tool>([
  ["weather", async ({ city }) => `sunny in ${city}`],
  ["page", async ({ slug }) => (await fetch(`https://docs.example.test/${slug}`)).text()],
]);

const CALL = /<function=([a-z_]+)>([\s\S]*?)<\/function>/g;
const PARAM = /<parameter=([a-z_]+)>([\s\S]*?)<\/parameter>/g;

function readArgs(body: string): Args {
  const out: Args = {};
  for (const m of body.matchAll(PARAM)) {
    out[m[1]] = m[2].trim();
  }
  return out;
}

export async function converse(
  complete: (log: string[]) => Promise<string>,
  log: string[],
): Promise<string> {
  for (let turn = 0; turn < 8; turn++) {
    const text = await complete(log);
    log.push(text);
    const found = [...text.matchAll(CALL)];
    if (found.length === 0) return text;
    for (const [, name, body] of found) {
      const tool = tools.get(name);
      const result = tool ? await tool(readArgs(body)) : "unknown";
      log.push(`<result>${result}</result>`);
    }
  }
  return "stopped";
}
