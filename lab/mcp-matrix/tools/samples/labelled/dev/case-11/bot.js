const fs = require("fs/promises");

async function listDir(dir) {
  return (await fs.readdir(dir)).join("\n");
}

async function appendLine(file, line) {
  await fs.appendFile(file, line + "\n");
  return "ok";
}

async function nextMove(client, history) {
  const res = await client.messages.create({
    model: "local-model",
    max_tokens: 800,
    messages: history,
  });
  return res.content[0].text;
}

async function run(client, goal) {
  const history = [{ role: "user", content: goal }];
  for (;;) {
    const raw = await nextMove(client, history);
    history.push({ role: "assistant", content: raw });
    let move;
    try {
      move = JSON.parse(raw);
    } catch {
      return raw;
    }
    let observation;
    switch (move.action) {
      case "list":
        observation = await listDir(move.dir);
        break;
      case "append":
        observation = await appendLine(move.file, move.line);
        break;
      default:
        return move.answer;
    }
    history.push({ role: "user", content: observation });
  }
}

module.exports = { run };
