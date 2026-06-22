import type { DataClient } from "./client";
import { createHttpDataClient } from "./http/client";
import { mockDataClient } from "./mock/client";

const DEFAULT_HTTP_BACKEND_ORIGIN =
  import.meta.env.VITE_DEFAULT_BACKEND_ORIGIN ?? "http://127.0.0.1:8000";

let activeDataClient: DataClient =
  import.meta.env.VITE_DATA_CLIENT === "mock"
    ? mockDataClient
    : createHttpDataClient(DEFAULT_HTTP_BACKEND_ORIGIN);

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
