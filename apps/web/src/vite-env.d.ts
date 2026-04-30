/// <reference types="vite/client" />

declare global {
  interface Window {
    __DATA_GENIE_RUNTIME_CONFIG__?: {
      apiBaseUrl?: string;
      devUserEmail?: string;
      devActorEnabled?: boolean;
    };
  }
}

export {};
