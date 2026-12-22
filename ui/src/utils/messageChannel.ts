/**
 * A request/response protocol over a WebSocket that carries one message per frame
 * (the API's bridges do the Content-Length framing of DAP and LSP).
 *
 * What both protocols share: messages wait until the socket opens, a request's
 * promise settles when its answer comes, and every request still waiting is refused
 * when the socket closes. Each protocol says how a message looks and is read.
 */
export interface MessageSocket {
  send(data: string): void;
  close(): void;
  onmessage: ((e: { data: unknown }) => void) | null;
  onclose: ((e: unknown) => void) | null;
  onopen: ((e: unknown) => void) | null;
  readyState: number;
}

type Listener = (payload: any) => void;

export abstract class MessageChannel {
  private queue: string[] = [];
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  private listeners = new Map<string, Listener[]>();
  closed = false;

  constructor(private socket: MessageSocket, private closedMessage: string) {
    socket.onopen = () => {
      for (const m of this.queue) socket.send(m);
      this.queue = [];
    };
    socket.onmessage = (e) => {
      let msg: any;
      try {
        msg = JSON.parse(String(e.data));
      } catch {
        return;
      }
      this.receive(msg);
    };
    socket.onclose = () => {
      this.closed = true;
      for (const p of this.pending.values()) p.reject(new Error(closedMessage));
      this.pending.clear();
      this.emit("$close", undefined);
    };
  }

  /** Called for every message the other side sends. */
  protected abstract receive(msg: any): void;

  protected send(message: object) {
    const text = JSON.stringify(message);
    if (this.socket.readyState === 1) this.socket.send(text);
    else this.queue.push(text);
  }

  /** Send *message*; the promise settles with the answer that names *id*. */
  protected ask<T>(id: number, message: object): Promise<T> {
    if (this.closed) return Promise.reject(new Error(this.closedMessage));
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.send(message);
    });
  }

  protected waiting(id: number): boolean {
    return this.pending.has(id);
  }

  /** Settle the request *id*: with *error* when given, else with *value*. */
  protected settle(id: number, error: Error | null, value?: unknown) {
    const p = this.pending.get(id);
    if (!p) return;
    this.pending.delete(id);
    if (error) p.reject(error);
    else p.resolve(value);
  }

  on(event: string, listener: Listener): () => void {
    this.listeners.set(event, [...(this.listeners.get(event) ?? []), listener]);
    return () => this.listeners.set(event, (this.listeners.get(event) ?? []).filter((l) => l !== listener));
  }

  protected emit(event: string, payload: unknown) {
    this.listeners.get(event)?.forEach((l) => l(payload));
  }

  close() {
    this.socket.close();
  }
}
