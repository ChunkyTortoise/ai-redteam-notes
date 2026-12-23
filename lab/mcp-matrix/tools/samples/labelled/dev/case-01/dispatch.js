const skills = require("./skills");

const BEGIN = "<|call|>";
const SEP = "<|args|>";
const END = "<|end|>";

function segments(completion) {
  return completion
    .split(BEGIN)
    .slice(1)
    .map((piece) => piece.split(END)[0])
    .filter((piece) => piece.includes(SEP));
}

async function handleCompletion(completion, context) {
  const outputs = [];
  for (const segment of segments(completion)) {
    const [name, json] = segment.split(SEP);
    const key = name.trim();
    if (!Object.hasOwn(skills, key)) {
      outputs.push({ name: key, error: "not available" });
      continue;
    }
    const value = await skills[key](JSON.parse(json), context);
    outputs.push({ name: key, value });
  }
  return outputs;
}

async function ask(backend, prompt, context) {
  const completion = await backend.complete({ prompt, temperature: 0 });
  return handleCompletion(completion.text, context);
}

module.exports = { ask, handleCompletion };
