import type { DataClient } from "./client";
import { createHttpDataClient } from "./http/client";
import { mockDataClient } from "./mock/client";

let activeDataClient: DataClient =
  import.meta.env.VITE_DATA_CLIENT === "mock"
    ? mockDataClient
    : createHttpDataClient("http://127.0.0.1:8000");

export function setActiveDataClient(client: DataClient) {
  activeDataClient = client;
}

export const dataClient: DataClient = new Proxy({} as DataClient, {
  get(_target, prop, receiver) {
    return Reflect.get(activeDataClient as object, prop, receiver);
  },
});

export { createHttpDataClient, mockDataClient };
export type { DataClient };
export * from "./types";
