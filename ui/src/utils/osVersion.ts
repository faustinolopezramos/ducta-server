/** "Darwin Kernel Version 27.2.0: Wed Oct 14…" -> "Darwin 27.2.0"; other strings up to 32 chars. */
export function shortOsVersion(raw: string | null | undefined): string {
  if (!raw) return "";
  const kernel = /^(\w+) Kernel Version ([\d.]+)/.exec(raw);
  if (kernel) return `${kernel[1]} ${kernel[2]}`;
  return raw.length > 32 ? `${raw.slice(0, 31)}…` : raw;
}
