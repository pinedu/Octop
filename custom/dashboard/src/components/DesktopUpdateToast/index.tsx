import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import cx from "classnames";
import { useDesktopUpdater } from "@custom/hooks/useDesktopUpdater";
import styles from "./index.module.less";

/**
 * Non-intrusive floating desktop update card (VS Code style):
 * - Automatically surfaces once a background download has been SHA-256 verified
 *   and is ready to apply (`phase === "ready"`), offering one-click "重启并更新".
 * - Also surfaces immediate feedback for manual "检查更新" clicks (progress,
 *   already up-to-date, or error with retry).
 * - Renders nothing in standard web browsers.
 */
export default function DesktopUpdateToast() {
  const { t } = useTranslation();
  const { available, state, checkForUpdates, installAndRestart } =
    useDesktopUpdater();
  const [dismissedKey, setDismissedKey] = useState<string | null>(null);
  const [installError, setInstallError] = useState<string | null>(null);

  const phase = state?.phase ?? "idle";
  const currentKey = state
    ? `${state.phase}:${state.releaseTag ?? ""}:${state.checkedAt ?? ""}`
    : null;

  useEffect(() => {
    if (phase !== "up-to-date" || !state?.manual || !currentKey) return;
    const timer = window.setTimeout(() => {
      setDismissedKey(currentKey);
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [currentKey, phase, state?.manual]);

  useEffect(() => {
    if (phase !== "error") {
      setInstallError(null);
    }
  }, [phase]);

  if (!available || !state || !currentKey) return null;

  const isReady = phase === "ready" || phase === "installing";
  const isManualFeedback =
    state.manual &&
    (phase === "downloading" ||
      phase === "verifying" ||
      phase === "up-to-date" ||
      phase === "error");

  if (!isReady && !isManualFeedback) return null;
  if (dismissedKey === currentKey && phase !== "installing") return null;

  const handleRestart = async () => {
    setInstallError(null);
    const res = await installAndRestart();
    if (!res.ok && res.error) {
      setInstallError(res.error);
    }
  };

  const versionLabel = state.latestVersion
    ? `v${state.latestVersion}`
    : "";

  return (
    <aside
      className={cx(
        styles.toast,
        phase === "error" && styles.toastError,
        phase === "up-to-date" && styles.toastSuccess,
      )}
      role="status"
      aria-live="polite"
      data-testid="zeron-desktop-update-toast"
    >
      <div className={styles.header}>
        <span
          className={cx(
            styles.iconWrap,
            isReady && styles.iconReady,
            phase === "error" && styles.iconError,
            phase === "up-to-date" && styles.iconSuccess,
          )}
          aria-hidden="true"
        >
          {isReady ? (
            <Sparkles size={16} strokeWidth={2} />
          ) : phase === "error" ? (
            <AlertCircle size={16} strokeWidth={2} />
          ) : phase === "up-to-date" ? (
            <CheckCircle2 size={16} strokeWidth={2} />
          ) : (
            <Download size={16} strokeWidth={2} />
          )}
        </span>

        <div className={styles.body}>
          <div className={styles.title}>
            {isReady
              ? t("desktopUpdate.readyTitle", "新版本 {{version}} 已就绪", {
                  version: versionLabel,
                })
              : phase === "downloading"
                ? t(
                    "desktopUpdate.downloadingTitle",
                    "正在下载新版本 {{version}}",
                    { version: versionLabel },
                  )
                : phase === "verifying"
                  ? t("desktopUpdate.verifyingTitle", "正在校验安装包…")
                  : phase === "up-to-date"
                    ? t("desktopUpdate.upToDateTitle", "当前已是最新版本")
                    : t("desktopUpdate.errorTitle", "检查更新失败")}
          </div>

          <div className={styles.desc}>
            {isReady
              ? t(
                  "desktopUpdate.readyDesc",
                  "安装包已在后台下载并校验完成，点击立即静默覆盖更新并重启。",
                )
              : phase === "downloading"
                ? state.progress !== null
                  ? t("desktopUpdate.downloadingPercent", "下载进度 {{percent}}%", {
                      percent: String(state.progress),
                    })
                  : t("desktopUpdate.downloadingWait", "正在从企业服务端获取安装包…")
                : phase === "verifying"
                  ? t("desktopUpdate.verifyingDesc", "正在执行 SHA-256 完整性校验…")
                  : phase === "up-to-date"
                    ? t(
                        "desktopUpdate.upToDateDesc",
                        "当前版本 v{{version}}。",
                        { version: state.currentVersion },
                      )
                    : installError ||
                      state.error ||
                      t("desktopUpdate.errorFallback", "请检查网络连接后重试。")}
          </div>

          {installError && isReady ? (
            <div className={styles.inlineError}>{installError}</div>
          ) : null}

          {phase === "downloading" && state.progress !== null ? (
            <div className={styles.progressTrack} aria-hidden="true">
              <div
                className={styles.progressBar}
                style={{ width: `${Math.max(4, Math.min(100, state.progress))}%` }}
              />
            </div>
          ) : null}
        </div>

        {phase !== "installing" ? (
          <button
            type="button"
            className={styles.closeBtn}
            aria-label={t("desktopUpdate.dismiss", "关闭提示")}
            onClick={() => setDismissedKey(currentKey)}
          >
            <X size={14} strokeWidth={2} />
          </button>
        ) : null}
      </div>

      {isReady ? (
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btnGhost}
            disabled={phase === "installing"}
            onClick={() => setDismissedKey(currentKey)}
          >
            {t("desktopUpdate.later", "稍后")}
          </button>
          <button
            type="button"
            className={styles.btnPrimary}
            disabled={phase === "installing"}
            onClick={() => void handleRestart()}
            data-testid="zeron-desktop-restart-update-btn"
          >
            {phase === "installing" ? (
              <>
                <RefreshCw size={13} className={styles.spin} />
                {t("desktopUpdate.installing", "正在启动更新…")}
              </>
            ) : (
              t("desktopUpdate.restartNow", "重启并更新")
            )}
          </button>
        </div>
      ) : phase === "error" ? (
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btnGhost}
            onClick={() => void checkForUpdates()}
          >
            <RefreshCw size={13} />
            {t("desktopUpdate.retry", "重试")}
          </button>
        </div>
      ) : null}
    </aside>
  );
}
