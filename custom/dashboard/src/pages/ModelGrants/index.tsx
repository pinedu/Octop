import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Drawer,
  Empty,
  Input,
  Modal,
  Segmented,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  Cpu,
  KeyRound,
  RefreshCw,
  Search,
  ShieldCheck,
  UserCheck,
  UserX,
  Users,
} from "lucide-react";
import PageShell from "@/layouts/PageShell";
import { request } from "@/api/request";
import { apiErrorMessage } from "@/utils/apiError";
import styles from "./index.module.less";

const { Text } = Typography;

interface CatalogModel {
  model_ref: string;
  provider_id: number;
  provider_name: string;
  provider_kind: string;
  model_id: string;
  name: string;
  input: string[];
  reasoning: boolean;
  context_window: number | null;
}

interface UserGrantSummary {
  id: number;
  username: string;
  display_name: string | null;
  email: string | null;
  role: string;
  role_name: string | null;
  disabled: boolean;
  group_ids: string[];
  direct_model_refs: string[];
  group_model_refs: string[];
  effective_model_refs: string[];
}

interface GroupGrantSummary {
  user_group_id: string;
  name: string;
  description: string | null;
  enabled: boolean;
  member_count: number;
  member_user_ids: number[];
  model_refs: string[];
  usable_model_refs: string[];
}

interface GrantsOverviewResponse {
  strict_mode: boolean;
  models: CatalogModel[];
  users: UserGrantSummary[];
  groups: GroupGrantSummary[];
}

type UserFilterMode = "all_users" | "unassigned" | "assigned" | "with_admins";

interface ProviderModelGroup {
  providerName: string;
  models: CatalogModel[];
}

function groupCatalogByProvider(models: CatalogModel[]): ProviderModelGroup[] {
  const map = new Map<string, CatalogModel[]>();
  for (const m of models) {
    const bucket = map.get(m.provider_name) ?? [];
    bucket.push(m);
    map.set(m.provider_name, bucket);
  }
  return Array.from(map.entries()).map(([providerName, list]) => ({
    providerName,
    models: list,
  }));
}

interface ModelSelectorProps {
  groupedModels: ProviderModelGroup[];
  selectedRefs: string[];
  inheritedRefs?: Set<string>;
  onChange: (next: string[]) => void;
}

function ModelSelector({
  groupedModels,
  selectedRefs,
  inheritedRefs,
  onChange,
}: ModelSelectorProps) {
  const { t } = useTranslation();
  const selectedSet = useMemo(() => new Set(selectedRefs), [selectedRefs]);
  const allRefs = useMemo(
    () => groupedModels.flatMap((g) => g.models.map((m) => m.model_ref)),
    [groupedModels],
  );

  const toggleOne = (ref: string, checked: boolean) => {
    const next = new Set(selectedSet);
    if (checked) next.add(ref);
    else next.delete(ref);
    onChange(Array.from(next).sort());
  };

  const toggleProvider = (providerModels: CatalogModel[]) => {
    const refs = providerModels.map((m) => m.model_ref);
    const allSelected = refs.every((ref) => selectedSet.has(ref));
    const next = new Set(selectedSet);
    if (allSelected) {
      for (const ref of refs) next.delete(ref);
    } else {
      for (const ref of refs) next.add(ref);
    }
    onChange(Array.from(next).sort());
  };

  if (groupedModels.length === 0) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={t("modelGrants.noModelsAvailable")}
      />
    );
  }

  return (
    <div className={styles.drawerSection}>
      <Space style={{ justifyContent: "space-between", width: "100%" }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {t("modelGrants.selectedCount", {
            selected: selectedRefs.length,
            total: allRefs.length,
          })}
        </Text>
        <Space size={6}>
          <Button
            size="small"
            onClick={() => onChange(Array.from(new Set(allRefs)).sort())}
          >
            {t("modelGrants.selectAll")}
          </Button>
          <Button size="small" onClick={() => onChange([])}>
            {t("modelGrants.clearAll")}
          </Button>
        </Space>
      </Space>

      {groupedModels.map((group) => {
        const groupAllSelected = group.models.every((m) =>
          selectedSet.has(m.model_ref),
        );
        return (
          <div key={group.providerName} className={styles.providerGroup}>
            <div className={styles.providerHeader}>
              <span className={styles.providerTitle}>{group.providerName}</span>
              <Button
                type="link"
                size="small"
                style={{ padding: 0, height: "auto" }}
                onClick={() => toggleProvider(group.models)}
              >
                {groupAllSelected
                  ? t("modelGrants.unselectProvider")
                  : t("modelGrants.selectProvider")}
              </Button>
            </div>
            {group.models.map((m) => {
              const checked = selectedSet.has(m.model_ref);
              const inherited = inheritedRefs?.has(m.model_ref) ?? false;
              return (
                <div key={m.model_ref} className={styles.modelCheckRow}>
                  <Checkbox
                    checked={checked}
                    onChange={(e) => toggleOne(m.model_ref, e.target.checked)}
                  >
                    <div className={styles.modelCheckMain}>
                      <span className={styles.modelCheckName}>{m.name}</span>
                      <span className={styles.modelCheckRef}>{m.model_ref}</span>
                    </div>
                  </Checkbox>
                  <Space size={4}>
                    {inherited ? (
                      <Tag color="cyan" style={{ margin: 0 }}>
                        {t("modelGrants.inheritedBadge")}
                      </Tag>
                    ) : null}
                    {m.reasoning ? (
                      <Tag color="purple" style={{ margin: 0 }}>
                        {t("modelGrants.reasoningBadge")}
                      </Tag>
                    ) : null}
                  </Space>
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}

export default function ModelGrantsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const [overview, setOverview] = useState<GrantsOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"users" | "groups">("users");

  // User filters & batch selection
  const [searchText, setSearchText] = useState("");
  const [userFilter, setUserFilter] = useState<UserFilterMode>("all_users");
  const [selectedUserIds, setSelectedUserIds] = useState<number[]>([]);

  // Per-user drawer state
  const [editingUser, setEditingUser] = useState<UserGrantSummary | null>(null);
  const [draftUserRefs, setDraftUserRefs] = useState<string[]>([]);
  const [savingUser, setSavingUser] = useState(false);

  // Batch modal state
  const [batchAction, setBatchAction] = useState<"grant" | "revoke" | null>(
    null,
  );
  const [draftBatchRefs, setDraftBatchRefs] = useState<string[]>([]);
  const [savingBatch, setSavingBatch] = useState(false);

  // Per-group drawer state
  const [editingGroup, setEditingGroup] = useState<GroupGrantSummary | null>(
    null,
  );
  const [draftGroupRefs, setDraftGroupRefs] = useState<string[]>([]);
  const [savingGroup, setSavingGroup] = useState(false);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await request<GrantsOverviewResponse>(
        "/ext/admin/model-grants/overview",
      );
      setOverview(data);
    } catch (err) {
      setError(apiErrorMessage(err, t("modelGrants.loadFailed"), t));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const models = overview?.models ?? [];
  const users = overview?.users ?? [];
  const groups = overview?.groups ?? [];

  const groupedModels = useMemo(() => groupCatalogByProvider(models), [models]);

  const modelLabelMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const m of models) {
      map.set(m.model_ref, `${m.name} (${m.provider_name})`);
    }
    return map;
  }, [models]);

  const groupNameMap = useMemo(() => {
    const map = new Map<string, GroupGrantSummary>();
    for (const g of groups) {
      map.set(g.user_group_id, g);
    }
    return map;
  }, [groups]);

  const stats = useMemo(() => {
    const activeNormals = users.filter(
      (u) => u.role !== "admin" && !u.disabled,
    );
    const assignedNormals = activeNormals.filter(
      (u) => u.effective_model_refs.length > 0,
    );
    const unassignedNormals = activeNormals.filter(
      (u) => u.effective_model_refs.length === 0,
    );
    const groupsWithModels = groups.filter(
      (g) => g.enabled && g.usable_model_refs.length > 0,
    );
    return {
      modelCount: models.length,
      normalTotal: activeNormals.length,
      assignedCount: assignedNormals.length,
      unassignedCount: unassignedNormals.length,
      groupTotal: groups.length,
      groupsWithModelsCount: groupsWithModels.length,
    };
  }, [models, users, groups]);

  const filteredUsers = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return users.filter((u) => {
      if (userFilter === "all_users" && u.role === "admin") return false;
      if (
        userFilter === "unassigned" &&
        (u.role === "admin" || u.effective_model_refs.length > 0)
      ) {
        return false;
      }
      if (
        userFilter === "assigned" &&
        (u.role === "admin" || u.effective_model_refs.length === 0)
      ) {
        return false;
      }
      if (!q) return true;
      return (
        u.username.toLowerCase().includes(q) ||
        (u.display_name || "").toLowerCase().includes(q) ||
        (u.email || "").toLowerCase().includes(q)
      );
    });
  }, [users, searchText, userFilter]);

  const openUserDrawer = (record: UserGrantSummary) => {
    setEditingUser(record);
    setDraftUserRefs([...record.direct_model_refs]);
  };

  const handleSaveUserGrants = async () => {
    if (!editingUser) return;
    setSavingUser(true);
    try {
      await request(`/ext/admin/model-grants/users/${editingUser.id}`, {
        method: "PUT",
        body: JSON.stringify({ model_refs: draftUserRefs }),
      });
      message.success(t("modelGrants.saveSuccess"));
      setEditingUser(null);
      await loadOverview();
    } catch (err) {
      message.error(apiErrorMessage(err, t("modelGrants.saveFailed"), t));
    } finally {
      setSavingUser(false);
    }
  };

  const handleSaveBatch = async () => {
    if (!batchAction || selectedUserIds.length === 0) return;
    if (draftBatchRefs.length === 0) {
      message.warning(t("modelGrants.batchSelectModelHint"));
      return;
    }
    setSavingBatch(true);
    try {
      await request("/ext/admin/model-grants/users/batch", {
        method: "POST",
        body: JSON.stringify({
          user_ids: selectedUserIds,
          action: batchAction,
          model_refs: draftBatchRefs,
        }),
      });
      message.success(t("modelGrants.batchSuccess"));
      setBatchAction(null);
      setDraftBatchRefs([]);
      setSelectedUserIds([]);
      await loadOverview();
    } catch (err) {
      message.error(apiErrorMessage(err, t("modelGrants.saveFailed"), t));
    } finally {
      setSavingBatch(false);
    }
  };

  const openGroupDrawer = (record: GroupGrantSummary) => {
    setEditingGroup(record);
    setDraftGroupRefs([...record.model_refs]);
  };

  const handleSaveGroupGrants = async () => {
    if (!editingGroup) return;
    setSavingGroup(true);
    try {
      await request(
        `/ext/admin/model-grants/groups/${encodeURIComponent(editingGroup.user_group_id)}`,
        {
          method: "PUT",
          body: JSON.stringify({ model_refs: draftGroupRefs }),
        },
      );
      message.success(t("modelGrants.saveSuccess"));
      setEditingGroup(null);
      await loadOverview();
    } catch (err) {
      message.error(apiErrorMessage(err, t("modelGrants.saveFailed"), t));
    } finally {
      setSavingGroup(false);
    }
  };

  const renderModelTags = (refs: string[], color: string) => {
    if (refs.length === 0) {
      return (
        <Text type="secondary" style={{ fontSize: 12 }}>
          —
        </Text>
      );
    }
    return (
      <div className={styles.tagList}>
        {refs.map((ref) => (
          <Tag key={ref} color={color} style={{ margin: 0 }}>
            {modelLabelMap.get(ref) ?? ref}
          </Tag>
        ))}
      </div>
    );
  };

  const userColumns: ColumnsType<UserGrantSummary> = [
    {
      title: t("modelGrants.colUser"),
      key: "user",
      width: 220,
      render: (_, record) => (
        <div className={styles.userCell}>
          <div className={styles.userNameRow}>
            <Text strong>{record.display_name || record.username}</Text>
            {record.role === "admin" ? (
              <Tag color="blue" style={{ margin: 0 }}>
                {t("modelGrants.roleAdmin")}
              </Tag>
            ) : null}
            {record.disabled ? (
              <Tag color="default" style={{ margin: 0 }}>
                {t("modelGrants.disabledTag")}
              </Tag>
            ) : null}
          </div>
          <span className={styles.userMeta}>
            @{record.username}
            {record.email ? ` · ${record.email}` : ""}
          </span>
        </div>
      ),
    },
    {
      title: t("modelGrants.colGroups"),
      key: "groups",
      width: 170,
      render: (_, record) =>
        record.group_ids.length === 0 ? (
          <Text type="secondary" style={{ fontSize: 12 }}>
            —
          </Text>
        ) : (
          <div className={styles.tagList}>
            {record.group_ids.map((gid) => {
              const g = groupNameMap.get(gid);
              return (
                <Tag
                  key={gid}
                  color={g && !g.enabled ? "default" : "geekblue"}
                  style={{ margin: 0 }}
                >
                  {g ? g.name : gid}
                </Tag>
              );
            })}
          </div>
        ),
    },
    {
      title: t("modelGrants.colDirectModels"),
      key: "direct",
      render: (_, record) =>
        record.role === "admin" ? (
          <Tag color="blue" style={{ margin: 0 }}>
            {t("modelGrants.adminAllModels")}
          </Tag>
        ) : (
          renderModelTags(record.direct_model_refs, "blue")
        ),
    },
    {
      title: t("modelGrants.colGroupModels"),
      key: "inherited",
      render: (_, record) =>
        record.role === "admin" ? (
          <Text type="secondary" style={{ fontSize: 12 }}>
            —
          </Text>
        ) : (
          renderModelTags(record.group_model_refs, "cyan")
        ),
    },
    {
      title: t("modelGrants.colEffective"),
      key: "effective",
      width: 150,
      render: (_, record) => {
        if (record.role === "admin") {
          return (
            <Tag color="blue" style={{ margin: 0 }}>
              {t("modelGrants.effectiveCount", {
                count: record.effective_model_refs.length,
              })}
            </Tag>
          );
        }
        if (record.effective_model_refs.length === 0) {
          return (
            <Tag color="warning" style={{ margin: 0 }}>
              {t("modelGrants.unassignedBadge")}
            </Tag>
          );
        }
        return (
          <Tag color="success" style={{ margin: 0 }}>
            {t("modelGrants.effectiveCount", {
              count: record.effective_model_refs.length,
            })}
          </Tag>
        );
      },
    },
    {
      title: t("modelGrants.colAction"),
      key: "action",
      width: 120,
      align: "right",
      render: (_, record) =>
        record.role === "admin" ? (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("modelGrants.adminExempt")}
          </Text>
        ) : (
          <Button
            type="link"
            size="small"
            onClick={() => openUserDrawer(record)}
          >
            {t("modelGrants.assignAction")}
          </Button>
        ),
    },
  ];

  const groupColumns: ColumnsType<GroupGrantSummary> = [
    {
      title: t("modelGrants.colGroupName"),
      key: "name",
      width: 240,
      render: (_, record) => (
        <div className={styles.userCell}>
          <div className={styles.userNameRow}>
            <Text strong>{record.name}</Text>
            <Tag
              color={record.enabled ? "success" : "default"}
              style={{ margin: 0 }}
            >
              {record.enabled
                ? t("modelGrants.groupEnabled")
                : t("modelGrants.groupDisabled")}
            </Tag>
          </div>
          {record.description ? (
            <span className={styles.userMeta}>{record.description}</span>
          ) : null}
        </div>
      ),
    },
    {
      title: t("modelGrants.colMembers"),
      dataIndex: "member_count",
      key: "member_count",
      width: 110,
      render: (count: number) => (
        <Text>{t("modelGrants.memberCount", { count })}</Text>
      ),
    },
    {
      title: t("modelGrants.colAssignedModels"),
      key: "models",
      render: (_, record) => renderModelTags(record.model_refs, "cyan"),
    },
    {
      title: t("modelGrants.colAction"),
      key: "action",
      width: 120,
      align: "right",
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          onClick={() => openGroupDrawer(record)}
        >
          {t("modelGrants.assignAction")}
        </Button>
      ),
    },
  ];

  const inheritedSetForEditingUser = useMemo(
    () => new Set(editingUser?.group_model_refs ?? []),
    [editingUser],
  );

  return (
    <PageShell
      title={t("modelGrants.title")}
      subtitle={t("modelGrants.subtitle")}
      actions={
        <Space wrap>
          <Button
            icon={<Cpu size={14} />}
            onClick={() => navigate("/admin/models")}
          >
            {t("modelGrants.manageProviders")}
          </Button>
          <Button
            icon={<Users size={14} />}
            onClick={() => navigate("/admin/users")}
          >
            {t("modelGrants.manageUsers")}
          </Button>
          <Button
            icon={<RefreshCw size={14} />}
            loading={loading}
            onClick={() => void loadOverview()}
          >
            {t("modelGrants.refresh")}
          </Button>
        </Space>
      }
    >
      <div className={styles.container}>
        <section className={styles.banner}>
          <div className={styles.bannerRow}>
            <div className={styles.bannerInfo}>
              <div className={styles.bannerTitle}>
                <ShieldCheck size={18} color="#1677ff" />
                <span>{t("modelGrants.policyTitle")}</span>
                <Tag color="blue" style={{ margin: 0 }}>
                  {overview?.strict_mode !== false
                    ? t("modelGrants.strictModeTag")
                    : t("modelGrants.standardModeTag")}
                </Tag>
              </div>
              <div className={styles.bannerDesc}>
                {t("modelGrants.policyDesc")}
              </div>
            </div>
          </div>
        </section>

        <div className={styles.statsGrid}>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>
              <Cpu size={14} /> {t("modelGrants.statUsableModels")}
            </span>
            <span className={styles.statValue}>{stats.modelCount}</span>
            <span className={styles.statSub}>
              {t("modelGrants.statUsableModelsSub")}
            </span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>
              <UserCheck size={14} /> {t("modelGrants.statAssignedUsers")}
            </span>
            <span className={styles.statValue}>
              {stats.assignedCount} / {stats.normalTotal}
            </span>
            <span className={styles.statSub}>
              {t("modelGrants.statAssignedUsersSub")}
            </span>
          </div>
          <div
            className={`${styles.statCard} ${
              stats.unassignedCount > 0 ? styles.statCardWarn : ""
            }`}
          >
            <span className={styles.statLabel}>
              <UserX size={14} /> {t("modelGrants.statUnassignedUsers")}
            </span>
            <span className={styles.statValue}>{stats.unassignedCount}</span>
            <span className={styles.statSub}>
              {t("modelGrants.statUnassignedUsersSub")}
            </span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>
              <KeyRound size={14} /> {t("modelGrants.statGrantedGroups")}
            </span>
            <span className={styles.statValue}>
              {stats.groupsWithModelsCount} / {stats.groupTotal}
            </span>
            <span className={styles.statSub}>
              {t("modelGrants.statGrantedGroupsSub")}
            </span>
          </div>
        </div>

        {error ? (
          <Alert type="error" showIcon message={error} />
        ) : null}

        {!loading && models.length === 0 ? (
          <Alert
            type="warning"
            showIcon
            message={t("modelGrants.noModelsBannerTitle")}
            description={t("modelGrants.noModelsBannerDesc")}
            action={
              <Button
                type="primary"
                size="small"
                onClick={() => navigate("/admin/models")}
              >
                {t("modelGrants.goConfigureModels")}
              </Button>
            }
          />
        ) : null}

        <Card className={styles.tableCard}>
          <Tabs
            activeKey={activeTab}
            onChange={(key) => setActiveTab(key as "users" | "groups")}
            items={[
              {
                key: "users",
                label: t("modelGrants.tabUsers", { count: stats.normalTotal }),
                children: (
                  <>
                    <div className={styles.toolbar}>
                      <div className={styles.toolbarLeft}>
                        <Input
                          allowClear
                          prefix={<Search size={14} />}
                          placeholder={t("modelGrants.searchUsersPlaceholder")}
                          value={searchText}
                          onChange={(e) => setSearchText(e.target.value)}
                          style={{ width: 240 }}
                        />
                        <Segmented<UserFilterMode>
                          value={userFilter}
                          onChange={setUserFilter}
                          options={[
                            {
                              label: t("modelGrants.filterNormalUsers"),
                              value: "all_users",
                            },
                            {
                              label: t("modelGrants.filterUnassigned"),
                              value: "unassigned",
                            },
                            {
                              label: t("modelGrants.filterAssigned"),
                              value: "assigned",
                            },
                            {
                              label: t("modelGrants.filterIncludeAdmins"),
                              value: "with_admins",
                            },
                          ]}
                        />
                      </div>
                      <div className={styles.toolbarRight}>
                        <Button
                          type="primary"
                          disabled={
                            selectedUserIds.length === 0 || models.length === 0
                          }
                          onClick={() => {
                            setDraftBatchRefs([]);
                            setBatchAction("grant");
                          }}
                        >
                          {t("modelGrants.batchGrant", {
                            count: selectedUserIds.length,
                          })}
                        </Button>
                        <Button
                          danger
                          disabled={selectedUserIds.length === 0}
                          onClick={() => {
                            setDraftBatchRefs([]);
                            setBatchAction("revoke");
                          }}
                        >
                          {t("modelGrants.batchRevoke", {
                            count: selectedUserIds.length,
                          })}
                        </Button>
                      </div>
                    </div>

                    <Table<UserGrantSummary>
                      rowKey="id"
                      loading={loading}
                      columns={userColumns}
                      dataSource={filteredUsers}
                      pagination={{ pageSize: 15, showSizeChanger: true }}
                      rowSelection={{
                        selectedRowKeys: selectedUserIds,
                        onChange: (keys) =>
                          setSelectedUserIds(keys.map((k) => Number(k))),
                        getCheckboxProps: (record) => ({
                          disabled: record.role === "admin",
                        }),
                      }}
                    />
                  </>
                ),
              },
              {
                key: "groups",
                label: t("modelGrants.tabGroups", { count: groups.length }),
                children: (
                  <>
                    <div className={styles.toolbar}>
                      <Text type="secondary" style={{ fontSize: 13 }}>
                        {t("modelGrants.groupsHint")}
                      </Text>
                      <Button
                        size="small"
                        onClick={() => navigate("/admin/users?tab=groups")}
                      >
                        {t("modelGrants.manageGroups")}
                      </Button>
                    </div>
                    <Table<GroupGrantSummary>
                      rowKey="user_group_id"
                      loading={loading}
                      columns={groupColumns}
                      dataSource={groups}
                      pagination={{ pageSize: 15, showSizeChanger: true }}
                      locale={{
                        emptyText: (
                          <Empty
                            image={Empty.PRESENTED_IMAGE_SIMPLE}
                            description={t("modelGrants.emptyGroups")}
                          />
                        ),
                      }}
                    />
                  </>
                ),
              },
            ]}
          />
        </Card>
      </div>

      <Drawer
        open={editingUser !== null}
        width={500}
        onClose={() => setEditingUser(null)}
        title={
          editingUser
            ? t("modelGrants.userDrawerTitle", {
                name: editingUser.display_name || editingUser.username,
              })
            : ""
        }
        extra={
          <Space>
            <Button onClick={() => setEditingUser(null)}>
              {t("common.cancel")}
            </Button>
            <Button
              type="primary"
              loading={savingUser}
              onClick={() => void handleSaveUserGrants()}
            >
              {t("modelGrants.save")}
            </Button>
          </Space>
        }
      >
        {editingUser ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            {editingUser.group_model_refs.length > 0 ? (
              <Alert
                type="info"
                showIcon
                message={t("modelGrants.inheritedNoticeTitle")}
                description={
                  <div className={styles.tagList} style={{ marginTop: 6 }}>
                    {editingUser.group_model_refs.map((ref) => (
                      <Tag key={ref} color="cyan" style={{ margin: 0 }}>
                        {modelLabelMap.get(ref) ?? ref}
                      </Tag>
                    ))}
                  </div>
                }
              />
            ) : null}
            <ModelSelector
              groupedModels={groupedModels}
              selectedRefs={draftUserRefs}
              inheritedRefs={inheritedSetForEditingUser}
              onChange={setDraftUserRefs}
            />
          </Space>
        ) : null}
      </Drawer>

      <Drawer
        open={editingGroup !== null}
        width={500}
        onClose={() => setEditingGroup(null)}
        title={
          editingGroup
            ? t("modelGrants.groupDrawerTitle", { name: editingGroup.name })
            : ""
        }
        extra={
          <Space>
            <Button onClick={() => setEditingGroup(null)}>
              {t("common.cancel")}
            </Button>
            <Button
              type="primary"
              loading={savingGroup}
              onClick={() => void handleSaveGroupGrants()}
            >
              {t("modelGrants.save")}
            </Button>
          </Space>
        }
      >
        {editingGroup ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            {!editingGroup.enabled ? (
              <Alert
                type="warning"
                showIcon
                message={t("modelGrants.groupDisabledWarn")}
              />
            ) : null}
            <ModelSelector
              groupedModels={groupedModels}
              selectedRefs={draftGroupRefs}
              onChange={setDraftGroupRefs}
            />
          </Space>
        ) : null}
      </Drawer>

      <Modal
        open={batchAction !== null}
        onCancel={() => setBatchAction(null)}
        onOk={() => void handleSaveBatch()}
        confirmLoading={savingBatch}
        okText={
          batchAction === "revoke"
            ? t("modelGrants.confirmBatchRevoke")
            : t("modelGrants.confirmBatchGrant")
        }
        okButtonProps={{ danger: batchAction === "revoke" }}
        title={
          batchAction === "revoke"
            ? t("modelGrants.batchRevokeTitle", {
                count: selectedUserIds.length,
              })
            : t("modelGrants.batchGrantTitle", {
                count: selectedUserIds.length,
              })
        }
        width={560}
      >
        <ModelSelector
          groupedModels={groupedModels}
          selectedRefs={draftBatchRefs}
          onChange={setDraftBatchRefs}
        />
      </Modal>
    </PageShell>
  );
}
