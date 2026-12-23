const TAG = /&lt;(\/?)(tool_call|result)&gt;/g;

function escapeHtml(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function highlight(entry: string): string {
  return escapeHtml(entry).replace(
    TAG,
    (match) => `<span class="tag">${match}</span>`,
  );
}

export function renderLog(entries: { role: string; text: string }[]): string {
  return entries
    .map((e) => `<li data-role="${escapeHtml(e.role)}">${highlight(e.text)}</li>`)
    .join("\n");
}
