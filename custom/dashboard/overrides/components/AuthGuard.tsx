import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { clearAuthToken, getAuthToken } from "@/api/request";
import { authApi, type OctopUser } from "@/api/modules/auth";
import { applyUserLocale } from "@/utils/locale";
import { isNetworkFetchError } from "@/utils/networkError";
import { CurrentUserProvider } from "@/hooks/useCurrentUser";
import { useTheme } from "@/context/ThemeContext";
import BootOfflinePanel from "@/components/BootOfflinePanel";
import BrandLoading from "@/components/BrandLoading";
import {
  hydrateCloudUiPreferences,
  resetCloudUiPreferencesSession,
} from "@custom/uiPreferencesSync";

interface AuthGuardProps {
  children: React.ReactNode;
}

/**
 * ZERON 薪莫愁 overlay for AuthGuard:
 * Hydrates cross-device cloud UI preferences (`/api/ext/ui-preferences`) right
 * after `/auth/me` and BEFORE binding user theme or mounting MainLayout/Chat,
 * so switching PCs, devices, or domains restores all personal UI settings cleanly.
 */
export default function AuthGuard({ children }: AuthGuardProps) {
  const navigate = useNavigate();
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  const [checking, setChecking] = useState(true);
  const [authed, setAuthed] = useState(false);
  const [user, setUser] = useState<OctopUser | null>(null);
  const { bindUser } = useTheme();
  useEffect(() => {
    bindUser(user?.id ?? null);
    return () => bindUser(null);
  }, [user?.id, bindUser]);
  const [offline, setOffline] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    let cancelled = false;

    const check = async () => {
      setOffline(false);
      try {
        const status = await authApi.getAuthStatus();

        if (status.setup_required) {
          resetCloudUiPreferencesSession();
          clearAuthToken();
          if (!cancelled) navigateRef.current("/setup", { replace: true });
          return;
        }

        const token = getAuthToken();
        if (!token) {
          resetCloudUiPreferencesSession();
          if (!cancelled) {
            setAuthed(false);
            navigateRef.current("/login", { replace: true });
          }
          return;
        }

        try {
          const me = await authApi.me();
          await applyUserLocale(me.locale);
          await hydrateCloudUiPreferences(me.id);
          if (!cancelled) {
            setUser(me);
            setAuthed(true);
            setChecking(false);
          }
        } catch (err) {
          if (cancelled) return;
          if (isNetworkFetchError(err)) {
            setOffline(true);
            setChecking(false);
            setAuthed(false);
            return;
          }
          resetCloudUiPreferencesSession();
          setAuthed(false);
          navigateRef.current("/login", { replace: true });
        }
      } catch (err) {
        if (cancelled) return;
        void err;
        setOffline(true);
        setChecking(false);
        setAuthed(false);
      }
    };

    void check();
    return () => {
      cancelled = true;
      resetCloudUiPreferencesSession();
    };
  }, [retryKey]);

  if (offline) {
    return (
      <BootOfflinePanel
        onRetry={() => {
          setChecking(true);
          setAuthed(false);
          setOffline(false);
          setRetryKey((k) => k + 1);
        }}
      />
    );
  }

  if (checking || !authed) {
    return <BrandLoading viewport />;
  }

  return (
    <CurrentUserProvider user={user} setUser={setUser}>
      {children}
    </CurrentUserProvider>
  );
}
