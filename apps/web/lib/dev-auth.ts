import { useSyncExternalStore } from "react";

import { getLocalStorageItem, setLocalStorageItem } from "@/lib/storage/browser-storage";

export const devAuthActorStorageKey = "data-genie-dev-actor";
const devAuthActorChangeEvent = "data-genie-dev-actor-change";

export type DevAuthActorId = "admin" | "member";

export type DevAuthActorProfile = {
  id: DevAuthActorId;
  displayName: string;
  email: string;
  isAdmin: boolean;
  principalIds: string[];
};

const defaultDevAuthActorId: DevAuthActorId = "admin";

function getConfiguredDevActorEnabled() {
  if (typeof window !== "undefined") {
    const runtimeEnabled = window.__DATA_GENIE_RUNTIME_CONFIG__?.devActorEnabled;
    if (runtimeEnabled === true) {
      return true;
    }
    if (runtimeEnabled === false) {
      return false;
    }
  }

  return import.meta.env.VITE_DATA_GENIE_ENABLE_DEV_ACTOR === "true";
}

export function isDevAuthActorEnabled() {
  return import.meta.env.DEV && getConfiguredDevActorEnabled();
}

const defaultDevAuthActors: Record<DevAuthActorId, DevAuthActorProfile> = {
  admin: {
    id: "admin",
    displayName: "Local Admin",
    email: "admin@example.com",
    isAdmin: true,
    principalIds: ["user:admin@example.com", "group:platform-admins", "group:platform"],
  },
  member: {
    id: "member",
    displayName: "Local Member",
    email: "member@example.com",
    isAdmin: false,
    principalIds: ["user:member@example.com", "group:platform"],
  },
};

function getConfiguredDevUserEmail() {
  const runtimeEmail = window.__DATA_GENIE_RUNTIME_CONFIG__?.devUserEmail;
  if (typeof runtimeEmail === "string" && runtimeEmail.trim().length > 0) {
    return runtimeEmail.trim();
  }

  const viteEmail = import.meta.env.VITE_DATA_GENIE_DEV_USER_EMAIL;
  if (typeof viteEmail === "string" && viteEmail.trim().length > 0) {
    return viteEmail.trim();
  }

  return null;
}

function buildPrincipalIds(email: string, groups: string[]) {
  return [`user:${email}`, ...groups];
}

function isDevAuthActorId(value: string | null): value is DevAuthActorId {
  return value === "admin" || value === "member";
}

export function getStoredDevAuthActorId(): DevAuthActorId {
  const storedValue = getLocalStorageItem(devAuthActorStorageKey);
  return isDevAuthActorId(storedValue) ? storedValue : defaultDevAuthActorId;
}

export function getDevAuthActorProfile(actorId: DevAuthActorId = getStoredDevAuthActorId()) {
  const actor = defaultDevAuthActors[actorId];
  const configuredEmail = typeof window === "undefined" ? null : getConfiguredDevUserEmail();

  if (!configuredEmail) {
    return actor;
  }

  return {
    ...actor,
    email: configuredEmail,
    principalIds: buildPrincipalIds(
      configuredEmail,
      actor.isAdmin ? ["group:platform-admins", "group:platform"] : ["group:platform"],
    ),
  };
}

export function getEnabledDevAuthActorProfile(actorId: DevAuthActorId = getStoredDevAuthActorId()) {
  if (!isDevAuthActorEnabled()) {
    return null;
  }

  return getDevAuthActorProfile(actorId);
}

export function buildDevAuthHeaders() {
  const actor = getDevAuthActorProfile();

  return {
    "X-Data-Genie-User": actor.email,
    "X-Data-Genie-Name": actor.displayName,
    "X-Data-Genie-Admin": actor.isAdmin ? "true" : "false",
    "X-Data-Genie-Principals": actor.principalIds.join(","),
  };
}

export function persistDevAuthActor(actorId: DevAuthActorId) {
  if (typeof window === "undefined") {
    return;
  }

  setLocalStorageItem(devAuthActorStorageKey, actorId);
  window.dispatchEvent(new CustomEvent(devAuthActorChangeEvent, { detail: actorId }));
}

function subscribeToDevAuthActor(callback: () => void) {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleChange = () => {
    callback();
  };
  const handleStorage = (event: StorageEvent) => {
    if (event.key === devAuthActorStorageKey) {
      callback();
    }
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(devAuthActorChangeEvent, handleChange);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(devAuthActorChangeEvent, handleChange);
  };
}

export function useDevAuthActorId() {
  return useSyncExternalStore(
    subscribeToDevAuthActor,
    getStoredDevAuthActorId,
    () => defaultDevAuthActorId,
  );
}
