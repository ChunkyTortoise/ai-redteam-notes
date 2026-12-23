export interface Found {
  name: string;
  payload: string;
}

export class MarkerScanner {
  private buffer = "";

  push(delta: string): Found[] {
    this.buffer += delta;
    const out: Found[] = [];
    for (;;) {
      const start = this.buffer.indexOf("[TOOL ");
      if (start < 0) break;
      const end = this.buffer.indexOf("[/TOOL]", start);
      if (end < 0) break;
      const head = this.buffer.indexOf("]", start);
      out.push({
        name: this.buffer.slice(start + 6, head).trim(),
        payload: this.buffer.slice(head + 1, end),
      });
      this.buffer = this.buffer.slice(end + 7);
    }
    return out;
  }
}
