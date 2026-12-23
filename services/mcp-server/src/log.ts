export function log(event: string, fields: Record<string, string> = {}): void {
  console.error(JSON.stringify({ event, ...fields }));
}
