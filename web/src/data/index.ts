import type { DataClient } from "./client";
import { mockDataClient } from "./mock/client";

export const dataClient: DataClient = mockDataClient;

export type { DataClient };
export * from "./types";
