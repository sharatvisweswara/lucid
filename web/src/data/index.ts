import type { DataClient } from "./client";
import { httpDataClient } from "./http/client";
import { mockDataClient } from "./mock/client";

export const dataClient: DataClient =
  import.meta.env.VITE_DATA_CLIENT === "http" ? httpDataClient : mockDataClient;

export type { DataClient };
export * from "./types";
