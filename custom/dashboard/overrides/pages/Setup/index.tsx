import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Alert, Button, Card, Space, Spin, Typography } from "antd";
import { ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import UpstreamSetupPage from "@upstream/pages/Setup/index.tsx";
import {
  DEFAULT_PLATFORM_POLICY,
  fetchPlatformPolicy,
  type ZeronPlatformPolicy,
} from "@custom/api/platformPolicy";

const { Title, Paragraph, Text } = Typography;

/**
 * ZERON 薪莫愁 Setup Page override.
 *
 * In managed business-platform delivery mode (`disable_setup_wizard=true`),
 * end users never see database configuration or model initialization steps:
 * - Normal state: immediately redirects to `/login`.
 * - Pending ops bootstrap (0 users): displays a read-only ops instruction card.
 * - Explicit opt-out (`ZERON_XMC_DISABLE_SETUP_WIZARD=false`): delegates to upstream.
 */
export default function ManagedSetupPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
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

  if (!policy) {
    return (
      <div
        style={{
          minHeight: "100dvh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "var(--fn-bg-layout)",
        }}
      >
        <Spin />
      </div>
    );
  }

  if (!policy.disable_setup_wizard) {
    return <UpstreamSetupPage />;
  }

  if (!policy.bootstrap_pending) {
    return <Navigate to="/login" replace />;
  }

  return (
    <div
      style={{
        minHeight: "100dvh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
        background: "var(--fn-bg-layout)",
      }}
    >
      <Card
        style={{
          maxWidth: 520,
          width: "100%",
          borderRadius: 14,
        }}
      >
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Space align="center" size={10}>
            <ShieldCheck size={24} color="#1677ff" />
            <Title level={4} style={{ margin: 0 }}>
              {t("managedSetup.title", {
                brand: policy.brand_name || DEFAULT_PLATFORM_POLICY.brand_name,
              })}
            </Title>
          </Space>
          <Paragraph type="secondary" style={{ marginBottom: 0 }}>
            {t("managedSetup.description")}
          </Paragraph>
          <Alert
            type="info"
            showIcon
            message={t("managedSetup.opsGuideTitle")}
            description={
              <Space direction="vertical" size={4}>
                <Text code>ZERON_XMC_BOOTSTRAP_ADMIN_USERNAME=admin</Text>
                <Text code>
                  ZERON_XMC_BOOTSTRAP_ADMIN_PASSWORD=&lt;强密码&gt;
                </Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {t("managedSetup.opsGuideHint")}
                </Text>
              </Space>
            }
          />
          <Button
            type="primary"
            block
            onClick={() => navigate("/login", { replace: true })}
          >
            {t("managedSetup.goToLogin")}
          </Button>
        </Space>
      </Card>
    </div>
  );
}
