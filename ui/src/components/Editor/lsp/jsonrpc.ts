/**
 * JSON-RPC 2.0 over a WebSocket that carries one message per frame — the
 * API's language-server bridge does the LSP Content-Length framing.
 */
import { MessageChannel, type MessageSocket } from "../../../utils/messageChannel";

export type Socket = MessageSocket;

export class JsonRpcConnection extends MessageChannel {
  private nextId = 1;

  constructor(socket: Socket) {
    super(socket, "language server disconnected");
  }

  private post(message: object) {
    this.send({ jsonrpc: "2.0", ...message });
  }

  request<T = any>(method: string, params?: unknown): Promise<T> {
    if (this.closed) return Promise.reject(new Error("language server disconnected"));
    const id = this.nextId++;
    return this.ask<T>(id, { jsonrpc: "2.0", id, method, params });
  }

  notify(method: string, params?: unknown) {
    if (!this.closed) this.post({ method, params });
  }

  protected receive(msg: any) {
    if (msg.id != null && ("result" in msg || "error" in msg) && this.waiting(msg.id)) {
      this.settle(msg.id, msg.error ? new Error(msg.error.message ?? "language server error") : null, msg.result);
      return;
    }
    if (msg.method && msg.id != null) {
      // A request from the server (workspace/configuration, window/workDoneProgress/create…):
      // answer so it does not wait; configuration gets one empty object per item.
      const result = msg.method === "workspace/configuration" ? (msg.params?.items ?? []).map(() => ({})) : null;
      this.post({ id: msg.id, result });
      return;
    }
    if (msg.method) this.emit(msg.method, msg.params);
  }
}
