/// <reference types="vite/client" />

import type { YtEvent } from "./lib/types";

declare global {
  interface Window {
    pywebview?: {
      api: Record<string, (...args: unknown[]) => Promise<unknown>>;
    };
    __ytEvent?: (event: YtEvent) => void;
    __ytStudioErrors?: string[];
    __ytStudioProbe?: Record<string, unknown>;
  }
}
