import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import UpstreamConnectorPickerPopover, {
  type ChatConnectorOption,
} from "@upstream/pages/Chat/components/ConnectorPickerPopover.tsx";
import {
  qxbConnectorApi,
  type QxbConnectorStatus,
} from "@custom/api/qxbConnector";
import { QxbTokenModal } from "@custom/components/QxbTokenModal";

export type { ChatConnectorOption };

interface ConnectorPickerPopoverProps {
  connectors: ChatConnectorOption[];
  selectedConnectors: string[];
  onConnectorsChange: (names: string[]) => void;
  onNavigateAway?: () => void;
}

const QXB_PENDING_SENTINEL = "__zeron_qxb_needs_token__";

export default function ConnectorPickerPopover({
  connectors,
  selectedConnectors,
  onConnectorsChange,
  onNavigateAway,
}: ConnectorPickerPopoverProps) {
  const { t } = useTranslation();
  const [qxbStatus, setQxbStatus] = useState<QxbConnectorStatus | null>(null);
  const [modalOpen, setModalOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void qxbConnectorApi
      .getStatus()
      .then((status) => {
        if (!cancelled) setQxbStatus(status);
      })
      .catch(() => {
        if (!cancelled) setQxbStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const needsFirstUseToken = Boolean(
    qxbStatus &&
      qxbStatus.exists &&
      qxbStatus.status === "active" &&
      !qxbStatus.configured &&
      !connectors.some((c) => c.kind === "qxb"),
  );

  const mergedConnectors = useMemo<ChatConnectorOption[]>(() => {
    if (!needsFirstUseToken || !qxbStatus) return connectors;
    const pendingOption: ChatConnectorOption = {
      mcp_server_name: QXB_PENDING_SENTINEL,
      label: `${qxbStatus.display_name}（${t("qxbToken.firstUseTag", "首次使用 · 输入令牌")}）`,
      kind: "qxb",
      default_open: false,
    };
    return [pendingOption, ...connectors];
  }, [connectors, needsFirstUseToken, qxbStatus, t]);

  const handleChange = (next: string[]) => {
    if (next.includes(QXB_PENDING_SENTINEL)) {
      setModalOpen(true);
      onConnectorsChange(next.filter((name) => name !== QXB_PENDING_SENTINEL));
      return;
    }
    onConnectorsChange(next);
  };

  return (
    <>
      <UpstreamConnectorPickerPopover
        connectors={mergedConnectors}
        selectedConnectors={selectedConnectors}
        onConnectorsChange={handleChange}
        onNavigateAway={onNavigateAway}
      />
      <QxbTokenModal
        open={modalOpen}
        endpoint={qxbStatus?.endpoint}
        onClose={() => setModalOpen(false)}
        onSaved={(saved) => {
          setQxbStatus(saved);
          if (saved.mcp_server_name) {
            const cleaned = selectedConnectors.filter(
              (n) => n !== QXB_PENDING_SENTINEL,
            );
            if (!cleaned.includes(saved.mcp_server_name)) {
              onConnectorsChange([...cleaned, saved.mcp_server_name]);
            }
          }
        }}
      />
    </>
  );
}
