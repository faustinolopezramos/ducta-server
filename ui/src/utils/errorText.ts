/** An error as a person reads it: the cause in one line, and the rest to open if needed. */
export interface ErrorParts {
  headline: string;
  /** The full text, when it says more than the headline. */
  detail: string | null;
}

const MAX_HEADLINE = 240;

/** Where an engine's message stops being the message: its query dump or its stack. */
const TECHNICAL = /\n?\s*(=== Streaming Query ===|== SQL|== DataFrame ==|JVM stacktrace:|Traceback \(most recent call last\):|Current Committed Offsets:)|\n\s+at\s+[\w$.]+\(/;

/**
 * Split an error into its cause and its technical text. Spark appends the whole
 * logical plan and a JVM stack to a streaming error: shown as is, the one line that
 * says what went wrong was lost in a wall of text.
 */
export function errorParts(text: string | null | undefined): ErrorParts | null {
  const full = text?.trim();
  if (!full) return null;
  const cut = full.search(TECHNICAL);
  const message = cut > 0 ? full.slice(0, cut) : full;
  const first = message.split("\n").map((l) => l.trim()).find(Boolean) ?? full.split("\n")[0].trim();
  const headline = first.length > MAX_HEADLINE ? `${first.slice(0, MAX_HEADLINE - 1).trimEnd()}…` : first;
  return { headline, detail: headline === full ? null : full };
}
