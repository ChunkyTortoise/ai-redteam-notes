const fs = require("fs");
const { XMLParser } = require("fast-xml-parser");

const handlers = {
  book(node, out) {
    out.push(`Book: ${node.title} (${node.year})`);
  },
  magazine(node, out) {
    out.push(`Magazine: ${node.title} issue ${node.issue}`);
  },
  dvd(node, out) {
    out.push(`Disc: ${node.title}`);
  },
};

function toList(value) {
  return Array.isArray(value) ? value : [value];
}

function convert(xml) {
  const doc = new XMLParser().parse(xml);
  const out = [];
  for (const [tag, value] of Object.entries(doc.catalog || {})) {
    const handler = handlers[tag];
    if (!handler) {
      console.warn("skipping element", tag);
      continue;
    }
    for (const node of toList(value)) {
      handler(node, out);
    }
  }
  return out.join("\n");
}

if (require.main === module) {
  console.log(convert(fs.readFileSync(process.argv[2], "utf8")));
}

module.exports = { convert };
