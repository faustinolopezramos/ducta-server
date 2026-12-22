/**
 * A Debug Adapter Protocol client over a WebSocket carrying one message per
 * frame (the API bridge does DAP's Content-Length framing).
 */
import { MessageChannel, type MessageSocket } from "../../utils/messageChannel";

export type DapSocket = MessageSocket;

export class DapClient extends MessageChannel {
  private seq = 1;

  constructor(socket: DapSocket) {
    super(socket, "The debug session ended");
  }

  request<T = any>(command: string, args?: unknown): Promise<T> {
    const seq = this.seq++;
    return this.ask<T>(seq, { seq, type: "request", command, arguments: args ?? {} });
  }

  protected receive(msg: any) {
    if (msg.type === "response") {
      this.settle(
        msg.request_seq,
        msg.success ? null : new Error(msg.message || `${msg.command} failed`),
        msg.body ?? {},
      );
    } else if (msg.type === "event") {
      this.emit(msg.event, msg.body);
    }
  }
}
