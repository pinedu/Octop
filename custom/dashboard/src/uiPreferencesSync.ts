import { getApiUrl } from "@/api/config";
import { getAuthToken, request } from "@/api/request";

interface UiPreferencesResponse {
  user_id: number;
  items: Record<string, string>;
  updated_at: number | null;
}

const LAST_SYNCED_USER_KEY = "zeron:ui-prefs:last-user";
const FLUSH_DEBOUNCE_MS = 400;
const SUFFIX_RE = /^[A-Za-z0-9._:-]{1,128}$/;

/**
 * Unscoped localStorage keys mirrored 1:1 with the server's
 * `/api/ext/ui-preferences` allowlist (must match `ui_preferences.py`).
 */
const EXACT_UNSCOPED_KEYS = new Set<string>([
  "octop:active-agent",
  "octop:layout-mode",
  "octop:sidebar-minimal-pane-v2",
  "octop:sidebar:collapsed",
  "octop:sidebar-nav-groups",
  "octop:minimal-agent-folders-collapsed",
  "octop:chat-sidebar:open",
  "octop:chat-sidebar:width",
  "octop:chat-dock:mode",
  "octop:chat-dock:size",
  "octop:collapse-thinking",
  "octop:collapse-thinking:team",
  "octop:experts-view",
  "octop:knowledge-bases-docs-view",
  "octop:knowledge-bases:list-collapsed",
  "octop:knowledge-bases:doc-tree-collapsed",
  "octop:skill-packages:list-collapsed",
  "octop:admin-agents-view",
  "octop:workspace-drawer-tree-collapsed",
  "octop:skill-drawer-tree-collapsed",
  "octop:remote-browser:ai-agent",
  "octop:remote-browser:ai-thread",
  "octop:terminal-ai-thread:ops-engineer:v1",
  "octop:terminal-ai-layout-v2",
  "terminal-theme",
  "octop.customMcp.probeOnSave",
  "zeron:project-sidebar:mode",
  "zeron:project-folders-collapsed",
  "zeron:studio-dock:split",
]);

const PREFIX_UNSCOPED_KEYS: readonly string[] = [
  "octop:chat-knowledge:",
  "octop:chat-connectors:",
];

const USER_SCOPED_CLOUD_KEYS = {
  appearance: (userId: number) => `theme:user:${userId}`,
  "hidden-shared-experts": (userId: number) =>
    `octop:hidden-shared-experts:${userId}`,
  "pinned-experts": (userId: number) => `octop:pinned-experts:${userId}`,
  "expert-sort": (userId: number) => `octop:expert-sort:${userId}`,
} as const;

type UserScopedCloudKey = keyof typeof USER_SCOPED_CLOUD_KEYS;

let hookInstalled = false;
let nativeSetItem: ((key: string, value: string) => void) | null = null;
let nativeRemoveItem: ((key: string) => void) | null = null;

let activeUserId: number | null = null;
let hydrating = false;
let flushTimer: ReturnType<typeof setTimeout> | null = null;
const pendingUpdates = new Map<string, string | null>();
const lastSyncedSnapshot = new Map<string, string>();

function isUnscopedSyncableKey(key: string): boolean {
  if (EXACT_UNSCOPED_KEYS.has(key)) return true;
  for (const prefix of PREFIX_UNSCOPED_KEYS) {
    if (key.startsWith(prefix)) {
      const suffix = key.slice(prefix.length);
      return SUFFIX_RE.test(suffix);
    }
  }
  return false;
}

export function toCloudPreferenceKey(
  localKey: string,
  userId: number,
): string | null {
  for (const [cloudKey, makeLocal] of Object.entries(USER_SCOPED_CLOUD_KEYS)) {
    if (localKey === makeLocal(userId)) {
      return cloudKey;
    }
  }
  if (isUnscopedSyncableKey(localKey)) {
    return localKey;
  }
  return null;
}

export function toLocalStorageKey(
  cloudKey: string,
  userId: number,
): string | null {
  if (cloudKey in USER_SCOPED_CLOUD_KEYS) {
    return USER_SCOPED_CLOUD_KEYS[cloudKey as UserScopedCloudKey](userId);
  }
  if (isUnscopedSyncableKey(cloudKey)) {
    return cloudKey;
  }
  return null;
}

function rawSetItem(key: string, value: string): void {
  if (typeof window === "undefined") return;
  try {
    if (nativeSetItem) {
      nativeSetItem.call(window.localStorage, key, value);
    } else {
      window.localStorage.setItem(key, value);
    }
  } catch {
    // quota / private mode
  }
}

function rawRemoveItem(key: string): void {
  if (typeof window === "undefined") return;
  try {
    if (nativeRemoveItem) {
      nativeRemoveItem.call(window.localStorage, key);
    } else {
      window.localStorage.removeItem(key);
    }
  } catch {
    // ignore
  }
}

function buildUpdatesPayload(): Record<string, string | null> | null {
  if (pendingUpdates.size === 0) return null;
  const payload: Record<string, string | null> = {};
  for (const [k, v] of pendingUpdates.entries()) {
    payload[k] = v;
  }
  pendingUpdates.clear();
  return payload;
}

function applySnapshotUpdates(updates: Record<string, string | null>): void {
  for (const [k, v] of Object.entries(updates)) {
    if (v === null) {
      lastSyncedSnapshot.delete(k);
    } else {
      lastSyncedSnapshot.set(k, v);
    }
  }
}

async function flushPendingUpdates(useKeepalive = false): Promise<void> {
  if (flushTimer !== null) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  const token = getAuthToken();
  if (!token || activeUserId === null) {
    pendingUpdates.clear();
    return;
  }
  const updates = buildUpdatesPayload();
  if (!updates) return;

  try {
    if (useKeepalive) {
      applySnapshotUpdates(updates);
      await fetch(getApiUrl("/ext/ui-preferences"), {
        method: "PATCH",
        keepalive: true,
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ updates }),
      });
      return;
    }

    const res = await request<UiPreferencesResponse>("/ext/ui-preferences", {
      method: "PATCH",
      body: JSON.stringify({ updates }),
    });
    if (res && typeof res.items === "object") {
      lastSyncedSnapshot.clear();
      for (const [k, v] of Object.entries(res.items)) {
        lastSyncedSnapshot.set(k, v);
      }
    } else {
      applySnapshotUpdates(updates);
    }
  } catch {
    // Keep local UI responsive; transient network failure will retry on next edit.
  }
}

function scheduleFlush(): void {
  if (flushTimer !== null) {
    clearTimeout(flushTimer);
  }
  flushTimer = setTimeout(() => {
    flushTimer = null;
    void flushPendingUpdates(false);
  }, FLUSH_DEBOUNCE_MS);
}

function queuePreferenceChange(localKey: string, value: string | null): void {
  if (hydrating || activeUserId === null) return;
  if (!getAuthToken()) return;

  const cloudKey = toCloudPreferenceKey(localKey, activeUserId);
  if (!cloudKey) return;

  const currentSynced = lastSyncedSnapshot.has(cloudKey)
    ? (lastSyncedSnapshot.get(cloudKey) ?? null)
    : null;
  if (value === currentSynced && !pendingUpdates.has(cloudKey)) {
    return;
  }

  pendingUpdates.set(cloudKey, value);
  scheduleFlush();
}

/**
 * Intercept allowlisted writes to `window.localStorage` once at app boot so every
 * upstream preference hook automatically syncs changes to `/api/ext/ui-preferences`
 * without editing any upstream React component or storage helper.
 */
export function installLocalStorageSyncHook(): void {
  if (hookInstalled || typeof window === "undefined") return;
  if (typeof Storage === "undefined" || !Storage.prototype) return;

  hookInstalled = true;
  nativeSetItem = Storage.prototype.setItem;
  nativeRemoveItem = Storage.prototype.removeItem;

  const origSet = nativeSetItem;
  const origRemove = nativeRemoveItem;

  Storage.prototype.setItem = function patchedSetItem(
    this: Storage,
    key: string,
    value: string,
  ): void {
    origSet.call(this, key, value);
    if (this === window.localStorage) {
      queuePreferenceChange(String(key), String(value));
    }
  };

  Storage.prototype.removeItem = function patchedRemoveItem(
    this: Storage,
    key: string,
  ): void {
    const keyStr = String(key);
    // Stop syncing immediately when auth_token is cleared during logout so the
    // follow-up `removeItem("octop:active-agent")` in clearAuthToken() never
    // erases the user's cloud-stored active expert.
    if (this === window.localStorage && keyStr === "auth_token") {
      resetCloudUiPreferencesSession(true);
    }
    origRemove.call(this, key);
    if (this === window.localStorage) {
      queuePreferenceChange(keyStr, null);
    }
  };

  window.addEventListener("pagehide", () => {
    if (pendingUpdates.size > 0) {
      void flushPendingUpdates(true);
    }
  });

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden" && pendingUpdates.size > 0) {
        void flushPendingUpdates(true);
      }
    });
  }
}

function listLocalStorageKeys(): string[] {
  if (typeof window === "undefined") return [];
  const keys: string[] = [];
  try {
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const k = window.localStorage.key(i);
      if (k) keys.push(k);
    }
  } catch {
    return [];
  }
  return keys;
}

/**
 * Pull cloud UI preferences into `localStorage` BEFORE AuthGuard mounts children
 * and BEFORE ThemeProvider.bindUser(userId) executes, so cross-device login or
 * domain switches restore theme, pinned/hidden experts, knowledge/connector
 * selections, and layout preferences immediately on first paint.
 */
export async function hydrateCloudUiPreferences(userId: number): Promise<void> {
  if (typeof window === "undefined" || !Number.isFinite(userId) || userId <= 0) {
    return;
  }
  installLocalStorageSyncHook();

  if (flushTimer !== null) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  pendingUpdates.clear();

  let cloud: UiPreferencesResponse | null = null;
  try {
    cloud = await request<UiPreferencesResponse>("/ext/ui-preferences", {
      method: "GET",
    });
  } catch {
    // Non-fatal: fall back to localStorage if extension endpoint is unreachable.
    activeUserId = userId;
    return;
  }

  const prevRaw = window.localStorage.getItem(LAST_SYNCED_USER_KEY);
  const prevUserId = prevRaw ? Number.parseInt(prevRaw, 10) : NaN;
  const switchedUser =
    Number.isFinite(prevUserId) && prevUserId > 0 && prevUserId !== userId;

  const cloudItems =
    cloud && cloud.items && typeof cloud.items === "object" ? cloud.items : {};
  const cloudInitialized = cloud?.updated_at !== null && cloud?.updated_at !== undefined;

  hydrating = true;
  try {
    lastSyncedSnapshot.clear();
    const existingKeys = listLocalStorageKeys();

    if (cloudInitialized) {
      // Cloud is authoritative: wipe stale local syncable keys (including keys left
      // by another account on the same device or deletions made on another device).
      for (const localKey of existingKeys) {
        const mapped = toCloudPreferenceKey(localKey, userId);
        if (mapped && !(mapped in cloudItems)) {
          rawRemoveItem(localKey);
        }
      }

      for (const [cloudKey, value] of Object.entries(cloudItems)) {
        if (typeof value !== "string") continue;
        const localKey = toLocalStorageKey(cloudKey, userId);
        if (!localKey) continue;
        rawSetItem(localKey, value);
        lastSyncedSnapshot.set(cloudKey, value);
        if (cloudKey === "appearance") {
          // Mirror to shared boot key so next cold load splash matches too.
          rawSetItem("theme", value);
        }
      }
    } else {
      // First-time cloud sync for this account: clear previous account's unscoped
      // keys if switching users, otherwise seed existing local prefs up to cloud.
      const seedUpdates: Record<string, string> = {};
      for (const localKey of existingKeys) {
        if (switchedUser && isUnscopedSyncableKey(localKey)) {
          rawRemoveItem(localKey);
          continue;
        }
        const cloudKey = toCloudPreferenceKey(localKey, userId);
        if (!cloudKey) continue;
        const val = window.localStorage.getItem(localKey);
        if (typeof val === "string") {
          seedUpdates[cloudKey] = val;
          lastSyncedSnapshot.set(cloudKey, val);
        }
      }
      if (Object.keys(seedUpdates).length > 0) {
        void request<UiPreferencesResponse>("/ext/ui-preferences", {
          method: "PATCH",
          body: JSON.stringify({ updates: seedUpdates }),
        }).catch(() => {
          /* retry on next preference change */
        });
      }
    }

    rawSetItem(LAST_SYNCED_USER_KEY, String(userId));
    activeUserId = userId;
  } finally {
    hydrating = false;
  }
}

export function resetCloudUiPreferencesSession(flush = false): void {
  if (
    flush &&
    pendingUpdates.size > 0 &&
    activeUserId !== null &&
    getAuthToken()
  ) {
    void flushPendingUpdates(true);
  }
  if (flushTimer !== null) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  pendingUpdates.clear();
  activeUserId = null;
}
