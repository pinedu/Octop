import { useEffect, useRef, useState } from "react";
import { Button, Space, Typography } from "antd";
import { KeyRound } from "lucide-react";
import { useTranslation } from "react-i18next";
import UpstreamWelcomeScreen, {
  type WelcomeQuickCard,
} from "@upstream/pages/Chat/components/WelcomeScreen.tsx";
import { useAgent } from "@/context/AgentContext";
import { CONNECTORS_CHANGED_EVENT } from "@/pages/Agent/Connectors/customMcpUtils";
import {
  qxbConnectorApi,
  type QxbConnectorStatus,
} from "@custom/api/qxbConnector";
import { QxbTokenModal } from "@custom/components/QxbTokenModal";

export type { WelcomeQuickCard };

interface WelcomeScreenProps {
  onPromptClick: (text: string, options?: { prefill?: boolean }) => void;
  agentName?: string | null;
  welcomeSuffix?: string | null;
  quickCards: WelcomeQuickCard[];
  hideMascot?: boolean;
  isTeam?: boolean;
}

const DISMISS_SESSION_KEY = "zeron:qxb-token-banner-dismissed";
const XINMOUCHOU_MEMBER_SLUGS = [
  "tong-bida",
  "cheng-mingbiao",
  "shi-daka",
  "qian-faquan",
];

function isDefaultGeneralAssistant(
  agent: {
    agent_id?: string | null;
    name?: string | null;
    template_name?: string | null;
    kind?: string | null;
  } | null,
): boolean {
  if (!agent || agent.kind === "team") return false;
  const aid = (agent.agent_id ?? "").trim();
  if (aid.endsWith("-assistant")) return true;
  if (agent.template_name === "general-assistant") return true;
  return (agent.name ?? "").trim() === "智能助手";
}

function isXinmouchouContext(
  agent: {
    agent_id?: string | null;
    template_name?: string | null;
  } | null,
): boolean {
  if (!agent) return false;
  const aid = (agent.agent_id ?? "").trim();
  const tpl = (agent.template_name ?? "").trim();
  if (aid.includes("xinmouchou") || tpl.includes("xinmouchou")) return true;
  return XINMOUCHOU_MEMBER_SLUGS.some(
    (slug) => aid.endsWith(`-${slug}`) || tpl === slug,
  );
}

export default function WelcomeScreen(props: WelcomeScreenProps) {
  const { t } = useTranslation();
  const { activeAgent } = useAgent();
  const rootRef = useRef<HTMLDivElement>(null);
  const [qxbStatus, setQxbStatus] = useState<QxbConnectorStatus | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [dismissed, setDismissed] = useState<boolean>(() => {
    try {
      return sessionStorage.getItem(DISMISS_SESSION_KEY) === "1";
    } catch {
      return false;
    }
  });

  const isGeneralDefault = isDefaultGeneralAssistant(activeAgent);
  const inXinmouchou = isXinmouchouContext(activeAgent);

  useEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const mascot = el.querySelector('[aria-label="Octop mascot"]');
    if (mascot) {
      mascot.setAttribute("aria-label", "ZERON 薪莫愁");
    }
  });

  useEffect(() => {
    if (!inXinmouchou) return;
    let cancelled = false;
    const load = () => {
      void qxbConnectorApi
        .getStatus()
        .then((status) => {
          if (!cancelled) setQxbStatus(status);
        })
        .catch(() => {
          if (!cancelled) setQxbStatus(null);
        });
    };
    load();
    window.addEventListener(CONNECTORS_CHANGED_EVENT, load);
    return () => {
      cancelled = true;
      window.removeEventListener(CONNECTORS_CHANGED_EVENT, load);
    };
  }, [inXinmouchou]);

  const showBanner = Boolean(
    inXinmouchou &&
      !dismissed &&
      qxbStatus &&
      qxbStatus.exists &&
      qxbStatus.status === "active" &&
      !qxbStatus.configured,
  );

  const effectiveProps: WelcomeScreenProps =
    isGeneralDefault && !props.isTeam
      ? {
          ...props,
          agentName: null,
          welcomeSuffix: null,
          quickCards: [],
          hideMascot: true,
        }
      : props;

  return (
    <div
      ref={rootRef}
      style={{ display: "contents" }}
    >
      {showBanner ? (
        <div
          style={{
            maxWidth: 720,
            margin: "12px auto 0",
            padding: "10px 14px",
            borderRadius: 12,
            border: "1px solid rgba(22, 119, 255, 0.25)",
            background: "rgba(22, 119, 255, 0.06)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <Space size={8} align="center" style={{ flex: 1, minWidth: 220 }}>
            <KeyRound size={16} color="#1677ff" />
            <Typography.Text style={{ fontSize: 13 }}>
              {t(
                "qxbToken.welcomeBannerText",
                "已启用薪莫愁专家协同环境，首次使用输入您的个人令牌即可持久启用实时数据与报表能力。",
              )}
            </Typography.Text>
          </Space>
          <Space size={6}>
            <Button
              size="small"
              type="text"
              onClick={() => {
                setDismissed(true);
                try {
                  sessionStorage.setItem(DISMISS_SESSION_KEY, "1");
                } catch {
                  // ignore storage errors
                }
              }}
            >
              {t("qxbToken.later", "稍后")}
            </Button>
            <Button
              size="small"
              type="primary"
              onClick={() => setModalOpen(true)}
            >
              {t("qxbToken.configureNow", "输入个人令牌")}
            </Button>
          </Space>
        </div>
      ) : null}

      <UpstreamWelcomeScreen {...effectiveProps} />

      <QxbTokenModal
        open={modalOpen}
        endpoint={qxbStatus?.endpoint}
        onClose={() => setModalOpen(false)}
        onSaved={(saved) => setQxbStatus(saved)}
      />
    </div>
  );
}
