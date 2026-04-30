import { useEffect, useState } from "react";

import { readStoredPreference, writeStoredPreference } from "@/lib/storage/preferences/registry";

export function useStoredValue<T>(storageKey: string, defaultValue: T) {
  const [value, setValue] = useState<T>(() => readStoredPreference(storageKey, defaultValue));

  useEffect(() => {
    setValue(readStoredPreference(storageKey, defaultValue));
  }, [defaultValue, storageKey]);

  function updateValue(nextValue: React.SetStateAction<T>) {
    setValue((currentValue) => {
      const resolvedValue =
        typeof nextValue === "function"
          ? (nextValue as (currentValue: T) => T)(currentValue)
          : nextValue;
      writeStoredPreference(storageKey, resolvedValue);
      return resolvedValue;
    });
  }

  return [value, updateValue] as const;
}
