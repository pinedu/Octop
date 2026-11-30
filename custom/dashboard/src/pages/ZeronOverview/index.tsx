import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Alert,
  Button,
  Card,
  Col,
  Form,
  Input,
  Row,
  Skeleton,
  Space,
  Tag,
  message,
} from "antd";
import {
  Database,
  GraduationCap,
  MessageSquareText,
  Puzzle,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  UserRoundPen,
} from "lucide-react";
import PageShell from "@/layouts/PageShell";
import { request } from "@/api/request";
import { getApiUrl } from "@/api/config";
import { useTheme } from "@/context/ThemeContext";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useServerTimezone } from "@/hooks/useServerTimezone";
import {
  formatServerDateTime,
  formatServerIsoDateTime,
} from "@/utils/formatMessageTime";
import { publicUrl } from "@/utils/publicUrl";
import {
  DEFAULT_ZERON_BRANDING,
  getZeronBranding,
  type ZeronBranding,
} from "@custom/boot";
import styles from "./index.module.less";

interface ExtensionHealth {
  status: string;
  extension: string;
  fork_version: string;
  database_bound: boolean;
  schema_version: number | null;
  expected_schema_version: number;
}

interface ProfileExtra {
  user_id: number;
  username: string;
  employee_no: string;
  department: string;
  job_title: string;
  cost_center: string;
  notes: string;
  updated_at: number | string | null;
}

function formatProfileUpdatedAt(
  updatedAt: number | string | null | undefined,
  serverTimezone: string,
): string {
  if (typeof updatedAt === "number") {
    return updatedAt > 0
      ? formatServerDateTime(updatedAt, serverTimezone)
      : "";
  }
  if (typeof updatedAt === "string") {
    const trimmed = updatedAt.trim();
    if (!trimmed) return "";
    if (/^\d+(?:\.\d+)?$/.test(trimmed)) {
      const epoch = Number(trimmed);
      return epoch > 0 ? formatServerDateTime(epoch, serverTimezone) : "";
    }
    return formatServerIsoDateTime(trimmed, serverTimezone);
  }
  return "";
}

interface ProfileFormValues {
  employee_no: string;
  department: string;
  job_title: string;
  cost_center: string;
  notes: string;
}

export default function ZeronOverviewPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { isDark } = useTheme();
  const user = useCurrentUser();
  const serverTimezone = useServerTimezone();
  const [form] = Form.useForm<ProfileFormValues>();

  const [branding, setBranding] = useState<ZeronBranding>(
    DEFAULT_ZERON_BRANDING,
  );
  const [health, setHealth] = useState<ExtensionHealth | null>(null);
  const [profile, setProfile] = useState<ProfileExtra | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  const applyProfileToForm = useCallback(
    (data: ProfileExtra) => {
      form.setFieldsValue({
        employee_no: data.employee_no ?? "",
        department: data.department ?? "",
        job_title: data.job_title ?? "",
        cost_center: data.cost_center ?? "",
        notes: data.notes ?? "",
      });
    },
    [form],
  );

  const loadOverview = useCallback(
    async (forceRefresh = false) => {
      setLoading(true);
      setProfileError(null);
      try {
        const [brandRes, healthRes, profileRes] = await Promise.allSettled([
          getZeronBranding(forceRefresh),
          fetch(getApiUrl("/ext/health"), {
            headers: { Accept: "application/json" },
          }).then((r) =>
            r.ok ? (r.json() as Promise<ExtensionHealth>) : null,
          ),
          request<ProfileExtra>("/ext/profile-extra"),
        ]);

        if (brandRes.status === "fulfilled") {
          setBranding(brandRes.value);
        }
        if (healthRes.status === "fulfilled") {
          setHealth(healthRes.value);
        } else {
          setHealth(null);
        }
        if (profileRes.status === "fulfilled") {
          setProfile(profileRes.value);
          applyProfileToForm(profileRes.value);
        } else {
          setProfileError(t("zeronOverview.loadProfileError"));
        }
      } finally {
        setLoading(false);
      }
    },
    [applyProfileToForm, t],
  );

  useEffect(() => {
    void loadOverview(false);
  }, [loadOverview]);

  const handleSaveProfile = async (values: ProfileFormValues) => {
    setSaving(true);
    try {
      const updated = await request<ProfileExtra>("/ext/profile-extra", {
        method: "PUT",
        body: JSON.stringify({
          employee_no: values.employee_no?.trim() ?? "",
          department: values.department?.trim() ?? "",
          job_title: values.job_title?.trim() ?? "",
          cost_center: values.cost_center?.trim() ?? "",
          notes: values.notes?.trim() ?? "",
        }),
      });
      setProfile(updated);
      applyProfileToForm(updated);
      setProfileError(null);
      message.success(t("zeronOverview.saveSuccess"));
    } catch {
      message.error(t("zeronOverview.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => {
    if (profile) {
      applyProfileToForm(profile);
    } else {
      form.resetFields();
    }
  };

  const pluginsPath =
    user?.role === "admin" ? "/admin/plugins" : "/personalization/plugins";

  const quickEntries = [
    {
      key: "chat",
      path: "/chat",
      icon: <MessageSquareText size={18} strokeWidth={1.8} />,
      title: t("zeronOverview.quickChat"),
      desc: t("zeronOverview.quickChatDesc"),
    },
    {
      key: "experts",
      path: "/experts",
      icon: <GraduationCap size={18} strokeWidth={1.8} />,
      title: t("zeronOverview.quickExperts"),
      desc: t("zeronOverview.quickExpertsDesc"),
    },
    {
      key: "knowledge",
      path: "/knowledge-bases",
      icon: <Database size={18} strokeWidth={1.8} />,
      title: t("zeronOverview.quickKnowledge"),
      desc: t("zeronOverview.quickKnowledgeDesc"),
    },
    {
      key: "plugins",
      path: pluginsPath,
      icon: <Puzzle size={18} strokeWidth={1.8} />,
      title: t("zeronOverview.quickPlugins"),
      desc: t("zeronOverview.quickPluginsDesc"),
    },
  ];

  const logoSrc = isDark
    ? publicUrl("logo_horizontal_white.png")
    : publicUrl("logo_horizontal_dark.png");

  return (
    <PageShell
      title={t("zeronOverview.title")}
      subtitle={t("zeronOverview.subtitle")}
      actions={
        <Button
          icon={<RefreshCw size={14} />}
          loading={loading}
          onClick={() => void loadOverview(true)}
        >
          {t("zeronOverview.refresh")}
        </Button>
      }
    >
      <div className={styles.container}>
        {/* Brand Identity & Extension Runtime Status */}
        <section className={styles.heroCard}>
          <div className={styles.heroTop}>
            <div className={styles.heroBrand}>
              <div className={styles.heroLogoRow}>
                <img
                  className={styles.heroLogo}
                  src={logoSrc}
                  alt={branding.product_name}
                />
                <span className={styles.heroTag}>
                  <Sparkles size={12} />
                  {t("zeronOverview.brandBannerTag")}
                </span>
              </div>
              <p className={styles.heroDesc}>
                {t("zeronOverview.brandBannerDesc")}
              </p>
            </div>
          </div>

          <div className={styles.statusStrip}>
            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>
                {t("zeronOverview.versionLabel")}
              </span>
              <span className={styles.statusValue}>
                {branding.product_name} v{branding.fork_version}
              </span>
            </div>

            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>
                {t("zeronOverview.releaseModeLabel")}
              </span>
              <span className={styles.statusValue}>
                <ShieldCheck size={15} color="#1677ff" />
                {branding.self_update_managed
                  ? t("zeronOverview.releaseModeManaged")
                  : t("zeronOverview.releaseModeStandard")}
              </span>
            </div>

            <div className={styles.statusItem}>
              <span className={styles.statusLabel}>
                {t("zeronOverview.healthLabel")}
              </span>
              <span className={styles.statusValue}>
                <Tag color={health?.status === "ok" ? "success" : "warning"}>
                  {health?.status === "ok"
                    ? t("zeronOverview.healthHealthy")
                    : t("zeronOverview.healthDegraded")}
                </Tag>
              </span>
            </div>

            {health ? (
              <div className={styles.statusItem}>
                <span className={styles.statusLabel}>
                  {t("zeronOverview.schemaLabel")}
                </span>
                <span className={styles.statusValue}>
                  v{health.schema_version ?? 0} / v
                  {health.expected_schema_version}
                </span>
              </div>
            ) : null}
          </div>
        </section>

        {/* Quick Navigation */}
        <section>
          <div className={styles.sectionHeader}>
            <h3 className={styles.sectionTitle}>
              {t("zeronOverview.quickAccessTitle")}
            </h3>
            <span className={styles.sectionDesc}>
              {t("zeronOverview.quickAccessDesc")}
            </span>
          </div>
          <Row gutter={[14, 14]}>
            {quickEntries.map((item) => (
              <Col key={item.key} xs={24} sm={12} lg={6}>
                <div
                  className={styles.quickCard}
                  role="button"
                  tabIndex={0}
                  onClick={() => navigate(item.path)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      navigate(item.path);
                    }
                  }}
                >
                  <div className={styles.quickCardIcon}>{item.icon}</div>
                  <div className={styles.quickCardTitle}>{item.title}</div>
                  <div className={styles.quickCardDesc}>{item.desc}</div>
                </div>
              </Col>
            ))}
          </Row>
        </section>

        {/* Editable Companion Member Profile (/api/ext/profile-extra) */}
        <section>
          <Card
            className={styles.profileCard}
            title={
              <span className={styles.sectionTitle}>
                <UserRoundPen size={16} />
                {t("zeronOverview.profileTitle")}
              </span>
            }
            extra={
              profile?.username ? (
                <Tag color="blue">@{profile.username}</Tag>
              ) : null
            }
          >
            <p className={styles.sectionDesc} style={{ marginTop: 0 }}>
              {t("zeronOverview.profileDesc")}
            </p>

            {profileError ? (
              <Alert
                type="warning"
                showIcon
                message={profileError}
                style={{ marginBottom: 16 }}
              />
            ) : null}

            {loading && !profile ? (
              <Skeleton active paragraph={{ rows: 4 }} />
            ) : (
              <Form<ProfileFormValues>
                form={form}
                layout="vertical"
                onFinish={(vals) => void handleSaveProfile(vals)}
              >
                <Row gutter={16}>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="employee_no"
                      label={t("zeronOverview.employeeNo")}
                    >
                      <Input
                        placeholder={t("zeronOverview.employeeNoPlaceholder")}
                        maxLength={64}
                      />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="department"
                      label={t("zeronOverview.department")}
                    >
                      <Input
                        placeholder={t("zeronOverview.departmentPlaceholder")}
                        maxLength={128}
                      />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="job_title"
                      label={t("zeronOverview.jobTitle")}
                    >
                      <Input
                        placeholder={t("zeronOverview.jobTitlePlaceholder")}
                        maxLength={128}
                      />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="cost_center"
                      label={t("zeronOverview.costCenter")}
                    >
                      <Input
                        placeholder={t("zeronOverview.costCenterPlaceholder")}
                        maxLength={64}
                      />
                    </Form.Item>
                  </Col>
                </Row>

                <Form.Item name="notes" label={t("zeronOverview.notes")}>
                  <Input.TextArea
                    rows={3}
                    placeholder={t("zeronOverview.notesPlaceholder")}
                    maxLength={500}
                    showCount
                  />
                </Form.Item>

                <div className={styles.profileFooter}>
                  <span className={styles.updatedMeta}>
                    {(() => {
                      const formatted = formatProfileUpdatedAt(
                        profile?.updated_at,
                        serverTimezone,
                      );
                      return formatted
                        ? `${t("zeronOverview.lastUpdated")}: ${formatted}`
                        : "";
                    })()}
                  </span>
                  <Space>
                    <Button
                      icon={<RotateCcw size={14} />}
                      onClick={handleReset}
                      disabled={saving}
                    >
                      {t("zeronOverview.resetProfile")}
                    </Button>
                    <Button
                      type="primary"
                      htmlType="submit"
                      icon={<Save size={14} />}
                      loading={saving}
                    >
                      {t("zeronOverview.saveProfile")}
                    </Button>
                  </Space>
                </div>
              </Form>
            )}
          </Card>
        </section>
      </div>
    </PageShell>
  );
}
