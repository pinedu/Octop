import { useEffect, useState } from "react";
import { Alert } from "antd";
import { useTranslation } from "react-i18next";
import UpstreamLoginPage from "@upstream/pages/Login/index.tsx";
import {
  fetchPlatformPolicy,
  type ZeronPlatformPolicy,
} from "@custom/api/platformPolicy";

/**
 * Thin wrapper around upstream LoginPage.
 *
 * Surfaces a clear non-interactive ops notice when the platform is waiting for
 * initial administrator provisioning (`bootstrap_pending=true`) instead of
 * redirecting end users to a database/model setup wizard.
 */
export default function ManagedLoginPage() {
  const { t } = useTranslation();
  const [policy, setPolicy] = useState<ZeronPlatformPolicy | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchPlatformPolicy(true).then((resolved) => {
      if (!cancelled) setPolicy(resolved);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      {policy?.disable_setup_wizard && policy.bootstrap_pending ? (
        <div
          style={{
            position: "fixed",
            top: 16,
            left: "50%",
            transform: "translateX(-50%)",
            zIndex: 1100,
            maxWidth: 560,
            width: "calc(100% - 32px)",
          }}
        >
          <Alert
            type="warning"
            showIcon
            message={t("managedSetup.loginPendingTitle")}
            description={t("managedSetup.loginPendingDesc")}
          />
        </div>
      ) : null}
      <UpstreamLoginPage />
    </>
  );
}
