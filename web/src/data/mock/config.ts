export const MOCK_LATENCY_MS = Number(import.meta.env.VITE_MOCK_LATENCY_MS ?? 300);
export const MOCK_ERROR_RATE = Number(import.meta.env.VITE_MOCK_ERROR_RATE ?? 0);
export const MOCK_FORCE_ERROR = import.meta.env.VITE_MOCK_FORCE_ERROR === "true";

let errorInjection = MOCK_FORCE_ERROR;

export function setMockErrorInjection(enabled: boolean) {
  errorInjection = enabled;
}

export function getMockErrorInjection(): boolean {
  return errorInjection;
}

export async function mockDelay(): Promise<void> {
  if (MOCK_LATENCY_MS > 0) {
    await new Promise((r) => setTimeout(r, MOCK_LATENCY_MS));
  }
  if (errorInjection || (MOCK_ERROR_RATE > 0 && Math.random() < MOCK_ERROR_RATE)) {
    throw { code: "MOCK_ERROR", message: "Simulated fetch failure" };
  }
}
