import { useState } from "react";
import { Alert, Button, Form, Input, Modal, Space, Switch, Typography } from "antd";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import { message } from "@/utils/antdMessage";
import { apiErrorMessage } from "@/utils/apiError";
import { notifyConnectorsChanged } from "@/pages/Agent/Connectors/customMcpUtils";
import {
  qxbConnectorApi,
  type QxbConnectorStatus,
} from "@custom/api/qxbConnector";

interface QxbTokenModalProps {
  open: boolean;
  endpoint?: string;
  onClose: () => void;
  onSaved?: (status: QxbConnectorStatus) => void;
}

export function QxbTokenModal({
  open,
  endpoint = "https://xbmcp.gshbzw.com/mcp",
  onClose,
  onSaved,
}: QxbTokenModalProps) {
  const { t } = useTranslation();
  const [form] = Form.useForm<{ token: string; default_open: boolean }>();
  const [saving, setSaving] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);

  const submit = async (verify: boolean) => {
    setErrorText(null);
    let values: { token: string; default_open: boolean };
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    const raw = (values.token || "").trim();
    if (!raw) {
      setErrorText(t("qxbToken.tokenRequired", "请输入您的个人接入令牌"));
      return;
    }
    setSaving(true);
    try {
      const saved = await qxbConnectorApi.saveToken({
        token: raw,
        verify,
        default_open: values.default_open !== false,
      });
      notifyConnectorsChanged();
      const toolCount = saved.tool_count;
      message.success(
        typeof toolCount === "number" && toolCount > 0
          ? t("qxbToken.saveVerifiedCount", {
              count: toolCount,
              defaultValue: `令牌已验证并加密保存（已发现 ${toolCount} 个工具）`,
            })
          : t("qxbToken.saveSuccess", "令牌已加密保存到您的个人环境"),
      );
      form.resetFields();
      onSaved?.(saved);
      onClose();
    } catch (err) {
      setErrorText(
        apiErrorMessage(
          err,
          t("qxbToken.saveFailed", "保存或校验令牌失败，请检查令牌是否正确"),
          t,
        ),
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onCancel={() => {
        if (!saving) {
          setErrorText(null);
          onClose();
        }
      }}
      title={
        <Space size={8}>
          <KeyRound size={17} />
          <span>{t("qxbToken.modalTitle", "配置薪莫愁数据平台个人令牌")}</span>
        </Space>
      }
      footer={
        <Space>
          <Button onClick={onClose} disabled={saving}>
            {t("common.cancel", "取消")}
          </Button>
          <Button
            onClick={() => void submit(false)}
            disabled={saving}
            title={t(
              "qxbToken.skipVerifyHint",
              "仅保存令牌而不立即发起远端校验",
            )}
          >
            {t("qxbToken.saveWithoutVerify", "直接保存")}
          </Button>
          <Button
            type="primary"
            loading={saving}
            onClick={() => void submit(true)}
          >
            {t("qxbToken.verifyAndSave", "验证并保存")}
          </Button>
        </Space>
      }
      destroyOnHidden
      maskClosable={!saving}
    >
      <Space direction="vertical" size={14} style={{ width: "100%" }}>
        <Alert
          type="info"
          showIcon
          icon={<ShieldCheck size={16} />}
          message={t(
            "qxbToken.isolationTitle",
            "一用户一令牌、互相隔离，首次输入后持久保存",
          )}
          description={
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("qxbToken.isolationDesc", {
                endpoint,
                defaultValue: `端点：${endpoint}（Streamable HTTP · Bearer 认证）。令牌仅加密保存在您个人账号与专属工作空间中，供薪莫愁专家团及日报/周报/月报/超欠付插件自动复用，其他用户不可访问。`,
              })}
            </Typography.Text>
          }
        />

        {errorText ? (
          <Alert type="error" showIcon message={errorText} />
        ) : null}

        <Form
          form={form}
          layout="vertical"
          initialValues={{ default_open: true }}
          onFinish={() => void submit(true)}
        >
          <Form.Item
            name="token"
            label={t("qxbToken.tokenLabel", "个人接入令牌（Bearer Token）")}
            rules={[
              {
                required: true,
                message: t(
                  "qxbToken.tokenRequired",
                  "请输入您的个人接入令牌",
                ),
              },
            ]}
            extra={t(
              "qxbToken.tokenHelp",
              "直接粘贴令牌（形如 qat_...）即可，自动兼容是否包含 Bearer 前缀。",
            )}
          >
            <Input.Password
              autoFocus
              autoComplete="off"
              placeholder={t("qxbToken.tokenPlaceholder", "粘贴您的个人令牌（qat_...）")}
            />
          </Form.Item>

          <Form.Item
            name="default_open"
            valuePropName="checked"
            label={t("qxbToken.defaultOpenLabel", "默认开启此连接器")}
            style={{ marginBottom: 0 }}
          >
            <Switch />
          </Form.Item>
        </Form>
      </Space>
    </Modal>
  );
}
