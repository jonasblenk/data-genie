export type ToastConfig = {
  title: string;
  body: string;
  tone: "success" | "error";
  duration?: number;
};

type ToastEntry = { config: ToastConfig; id: number };

let entry: ToastEntry | null = null;
const listeners = new Set<() => void>();
let nextId = 0;

export function showToast(config: ToastConfig) {
  entry = { config, id: ++nextId };
  for (const l of listeners) l();
}

export function subscribeToast(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getToastSnapshot(): ToastEntry | null {
  return entry;
}
