import {
  useState,
  useEffect,
  useRef,
  useCallback,
  type ReactNode,
} from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Button, Checkbox, ConfigProvider, Input, theme as antdTheme } from "antd";
import { Fingerprint, KeyRound, Lock, User } from "lucide-react";
import { useTranslation } from "react-i18next";

import { message } from "@/utils/antdMessage";
import {
  clearAuthToken,
  setAuthToken,
  setRememberLoginPreference,
} from "@/api";
import {
  authApi,
  isMfaChallenge,
  type LdapStatus,
  type MfaChallengeResponse,
  type MfaMethod,
  type OauthProviderStatus,
} from "@/api/modules/auth";
import {
  desktopLocalAutoLoginHeld,
  isLocalDesktopUser,
  releaseDesktopLocalAutoLogin,
  renewDesktopSession,
} from "@/api/desktopSession";
import { apiErrorMessage } from "@/utils/apiError";
import { publicUrl } from "@/utils/publicUrl";
import { refreshServerLabels } from "@/i18n";
import { applyUserLocale, applyGuestLocale } from "@/utils/locale";
import {
  isSsoPopup,
  isSsoPopupMessage,
  notifySsoOpener,
  openSsoPopup,
} from "@/utils/ssoPopup";
import {
  isConditionalMediationAvailable,
  isWebAuthnAbortError,
  isWebAuthnAvailable,
  isWebAuthnIpHost,
  webauthnErrorMessage,
  webauthnGet,
  webauthnGetConditional,
} from "@/utils/webauthn";
import { isDesktopShell } from "@/utils/desktopBridge";
import CaptchaField, {
  type CaptchaFieldHandle,
} from "@/pages/Login/CaptchaField";
import ForgotPasswordModal from "@/pages/Login/ForgotPasswordModal";
import { type PublicCaptchaConfig } from "@/pages/Login/captchaAdapters";
import feishuIcon from "@/assets/channels/feishu.svg";
import dingtalkIcon from "@/assets/channels/dingtalk.svg";
import wecomIcon from "@/assets/channels/wecom.svg";
import googleIcon from "@/assets/providers/google.svg";
import {
  fetchPlatformPolicy,
  type ZeronPlatformPolicy,
} from "@custom/api/platformPolicy";
import SiteGalaxyCanvas from "@custom/components/ZeronLogin/SiteGalaxyCanvas";
import styles from "@custom/components/ZeronLogin/index.module.less";

// Per page load, not per mount: stops a renew/refuse cycle from ping-ponging
// between /login and /chat.
let desktopAutoLoginTried = false;

type MfaStepMode = "totp" | "recovery" | "passkey";

function providerLabel(
  provider: OauthProviderStatus,
  t: (key: string, opts?: Record<string, string>) => string,
): string {
  const name = provider.display_name.trim();
  if (name) return name;
  return t(`login.providerKind.${provider.kind}`, {
    defaultValue: provider.kind,
  });
}

function providerIcon(provider: OauthProviderStatus): ReactNode {
  if (provider.kind === "feishu") {
    return (
      <img src={feishuIcon} alt="" width={16} height={16} draggable={false} />
    );
  }
  if (provider.kind === "dingtalk") {
    return (
      <img src={dingtalkIcon} alt="" width={16} height={16} draggable={false} />
    );
  }
  if (provider.kind === "wecom") {
    return (
      <img src={wecomIcon} alt="" width={16} height={16} draggable={false} />
    );
  }
  const name = provider.display_name.trim().toLowerCase();
  if (
    provider.kind === "oidc" &&
    (name === "google" || name.includes("google"))
  ) {
    return (
      <img src={googleIcon} alt="" width={16} height={16} draggable={false} />
    );
  }
  return <KeyRound size={15} />;
}

function defaultMfaMode(methods: MfaMethod[]): MfaStepMode {
  if (methods.includes("totp")) return "totp";
  if (methods.includes("webauthn")) return "passkey";
  if (methods.includes("recovery")) return "recovery";
  return "totp";
}

function mfaHintKey(methods: MfaMethod[], mode: MfaStepMode): string {
  if (mode === "passkey") return "login.mfaHintPasskey";
  if (mode === "recovery") return "login.mfaHintRecovery";
  if (methods.includes("webauthn") || methods.includes("recovery")) {
    return "login.mfaHint";
  }
  return "login.mfaHintTotp";
}

/**
 * Scheme A frameless obsidian Login page featuring the 3D Construction-Site
 * Business Galaxy closed-loop canvas and a pure, clutter-free login atelier.
 *
 * Preserves 100% of upstream auth capabilities (password, LDAP, slider/remote
 * captcha, remember me, forgot password, Passkey + Conditional UI, OAuth SSO,
 * MFA TOTP/recovery/WebAuthn, desktop local account, and managed bootstrap
 * notice).
 */
export default function ManagedLoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [policy, setPolicy] = useState<ZeronPlatformPolicy | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [loading, setLoading] = useState(false);
  const [providers, setProviders] = useState<OauthProviderStatus[]>([]);
  const [ldap, setLdap] = useState<LdapStatus | null>(null);
  const [ssoLoadingKind, setSsoLoadingKind] = useState<string | null>(null);
  const [captchaReady, setCaptchaReady] = useState(false);
  const [captchaResetKey, setCaptchaResetKey] = useState(0);
  const [showForgotHelp, setShowForgotHelp] = useState(false);
  const [showCreateLocal, setShowCreateLocal] = useState(false);
  const [localAccountExists, setLocalAccountExists] = useState(false);
  const [localLoading, setLocalLoading] = useState(false);
  const [captcha, setCaptcha] = useState<PublicCaptchaConfig>({
    provider: "slider",
  });
  const captchaRef = useRef<CaptchaFieldHandle>(null);

  const [mfaChallenge, setMfaChallenge] = useState<MfaChallengeResponse | null>(
    null,
  );
  const [mfaMode, setMfaMode] = useState<MfaStepMode>("totp");
  const [mfaCode, setMfaCode] = useState("");
  const [passkeyAvailable] = useState(() => isWebAuthnAvailable());
  const [passkeyIpHost] = useState(() => isWebAuthnIpHost());
  const [passwordlessLogin, setPasswordlessLogin] = useState(false);
  const [conditionalOk, setConditionalOk] = useState(false);
  const conditionalAbortRef = useRef<AbortController | null>(null);

  // Flag dark login surface for floating Linux caption buttons.
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.zeronLoginDark = "";
    return () => {
      delete root.dataset.zeronLoginDark;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetchPlatformPolicy(true).then((resolved) => {
      if (!cancelled) setPolicy(resolved);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    void applyGuestLocale();
  }, []);

  useEffect(() => {
    if (desktopAutoLoginTried) return;
    desktopAutoLoginTried = true;
    if (desktopLocalAutoLoginHeld()) return;
    let cancelled = false;
    void renewDesktopSession().then((issued) => {
      if (
        cancelled ||
        !issued?.access_token ||
        !isLocalDesktopUser(issued.access_token)
      ) {
        return;
      }
      setAuthToken(issued.access_token, true);
      navigate("/chat", { replace: true });
    });
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  useEffect(() => {
    let cancelled = false;
    void isConditionalMediationAvailable().then((ok) => {
      if (!cancelled) setConditionalOk(ok);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    authApi
      .getAuthStatus()
      .then((status) => {
        if (cancelled) return;
        if (status.setup_required) {
          clearAuthToken();
          navigate("/setup", { replace: true });
          return;
        }
        if (isDesktopShell()) {
          setShowCreateLocal(true);
          setLocalAccountExists(status.local_account);
        }
        authApi
          .getOauthStatus()
          .then((next) => {
            if (!cancelled) {
              setProviders(next.providers.filter((item) => item.enabled));
            }
          })
          .catch(() => {});
        authApi
          .getLdapStatus()
          .then((next) => {
            if (!cancelled) setLdap(next);
          })
          .catch(() => {});
        authApi
          .getPasskeyLoginStatus()
          .then((next) => {
            if (!cancelled) {
              setPasswordlessLogin(next.passwordless_login === true);
            }
          })
          .catch(() => {});
        authApi
          .getCaptcha()
          .then((next) => {
            if (!cancelled) setCaptcha(next);
          })
          .catch(() => {
            if (!cancelled) setCaptcha({ provider: "slider" });
          });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  useEffect(() => {
    const code = searchParams.get("oidc_error");
    if (!code) return;
    if (notifySsoOpener({ ok: false, error: code })) return;
    message.error(
      t(`login.oidcError.${code}`, {
        defaultValue: t("login.oidcError.generic"),
      }),
    );
    navigate("/login", { replace: true });
  }, [navigate, searchParams, t]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!isSsoPopupMessage(event, window.location.origin) || !event.data.ok) {
        if (
          isSsoPopupMessage(event, window.location.origin) &&
          !event.data.ok
        ) {
          setSsoLoadingKind(null);
          const code = event.data.error || "generic";
          message.error(
            t(`login.oidcError.${code}`, {
              defaultValue: t("login.oidcError.generic"),
            }),
          );
        }
        return;
      }
      if (event.data.access_token) {
        setAuthToken(event.data.access_token, event.data.remember ?? true);
      }
      window.location.replace(event.data.redirect || "/chat");
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [t]);

  const resetCaptcha = () => {
    setCaptchaReady(false);
    setCaptchaResetKey((k) => k + 1);
  };

  const finishLogin = useCallback(
    async (accessToken: string, locale: string | null | undefined) => {
      conditionalAbortRef.current?.abort();
      setAuthToken(accessToken, remember);
      setMfaChallenge(null);
      setMfaCode("");
      const applied = await applyUserLocale(locale);
      void refreshServerLabels(applied);
      navigate("/chat", { replace: true });
    },
    [navigate, remember],
  );

  useEffect(() => {
    if (
      mfaChallenge ||
      !passwordlessLogin ||
      !passkeyAvailable ||
      passkeyIpHost ||
      !conditionalOk
    ) {
      return;
    }
    let cancelled = false;
    const ac = new AbortController();
    conditionalAbortRef.current = ac;
    void (async () => {
      try {
        const options = await authApi.passkeyLoginOptions();
        if (cancelled || ac.signal.aborted) return;
        const credential = await webauthnGetConditional(options, ac.signal);
        if (cancelled || ac.signal.aborted) return;
        setLoading(true);
        const res = await authApi.passkeyLoginVerify(credential);
        await finishLogin(res.access_token, res.user.locale);
      } catch (err) {
        if (cancelled || ac.signal.aborted || isWebAuthnAbortError(err)) {
          return;
        }
        const name =
          err && typeof err === "object" && "name" in err
            ? String((err as { name?: string }).name || "")
            : "";
        if (name === "NotAllowedError") return;
        message.error(
          webauthnErrorMessage(err, t) ??
            apiErrorMessage(err, t("login.passkeyFailed"), t),
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      ac.abort();
      if (conditionalAbortRef.current === ac) {
        conditionalAbortRef.current = null;
      }
    };
  }, [
    conditionalOk,
    finishLogin,
    mfaChallenge,
    passkeyAvailable,
    passkeyIpHost,
    passwordlessLogin,
    t,
  ]);

  const clearMfaStep = () => {
    setMfaChallenge(null);
    setMfaCode("");
    setPassword("");
    resetCaptcha();
  };

  const onSso = async (kind: string) => {
    setSsoLoadingKind(kind);
    setRememberLoginPreference(remember);
    let popup: Window | null = null;
    if (kind !== "oidc") {
      popup = openSsoPopup();
    }
    try {
      const { authorization_url } = await authApi.startOauth(kind, "/chat");
      if (kind === "oidc") {
        window.location.href = authorization_url;
        return;
      }
      if (popup && !popup.closed) {
        popup.location.href = authorization_url;
        const timer = window.setInterval(() => {
          if (!popup || popup.closed) {
            window.clearInterval(timer);
            setSsoLoadingKind((current) => (current === kind ? null : current));
          }
        }, 400);
      } else {
        popup?.close();
        message.error(t("account.ssoPopupBlocked"));
        setSsoLoadingKind(null);
      }
    } catch (err) {
      popup?.close();
      message.error(apiErrorMessage(err, t("login.oidcStartFailed"), t));
      setSsoLoadingKind(null);
    }
  };

  const handleLocalAccount = async () => {
    if (!localAccountExists) {
      navigate("/setup?localAccount=1");
      return;
    }
    setLocalLoading(true);
    try {
      releaseDesktopLocalAutoLogin();
      const issued = await renewDesktopSession();
      if (!issued?.access_token || !isLocalDesktopUser(issued.access_token)) {
        message.error(t("login.localSignInFailed"));
        return;
      }
      setAuthToken(issued.access_token, true);
      navigate("/chat", { replace: true });
    } finally {
      setLocalLoading(false);
    }
  };

  const handleLogin = async () => {
    if (!username || !password || !captchaReady) return;
    setLoading(true);
    try {
      const token = await captchaRef.current?.getToken();
      const res = await authApi.login(username, password, token);
      if (isMfaChallenge(res)) {
        setMfaChallenge(res);
        setMfaMode(defaultMfaMode(res.methods));
        setMfaCode("");
        setPassword("");
        return;
      }
      await finishLogin(res.access_token, res.user.locale);
    } catch (err) {
      message.error(apiErrorMessage(err, t("login.failed"), t));
      resetCaptcha();
    } finally {
      setLoading(false);
    }
  };

  const handleMfaVerify = async () => {
    if (!mfaChallenge || !mfaCode.trim()) return;
    setLoading(true);
    try {
      const method: MfaMethod = mfaMode === "recovery" ? "recovery" : "totp";
      const res = await authApi.mfaVerify({
        mfa_token: mfaChallenge.mfa_token,
        method,
        code: mfaCode.trim(),
      });
      await finishLogin(res.access_token, res.user.locale);
    } catch (err) {
      message.error(apiErrorMessage(err, t("login.mfaFailed"), t));
    } finally {
      setLoading(false);
    }
  };

  const handleMfaPasskey = async () => {
    if (!mfaChallenge) return;
    if (!passkeyAvailable) {
      message.warning(t("login.mfaPasskeyUnavailable"));
      return;
    }
    if (passkeyIpHost) {
      message.warning(t("apiErrors.WEBAUTHN_INVALID_DOMAIN"));
      return;
    }
    setLoading(true);
    try {
      const options = await authApi.mfaPasskeyOptions(mfaChallenge.mfa_token);
      const credential = await webauthnGet(options);
      const res = await authApi.mfaVerify({
        mfa_token: mfaChallenge.mfa_token,
        method: "webauthn",
        credential,
      });
      await finishLogin(res.access_token, res.user.locale);
    } catch (err) {
      message.error(
        webauthnErrorMessage(err, t) ??
          apiErrorMessage(err, t("login.mfaFailed"), t),
      );
    } finally {
      setLoading(false);
    }
  };

  const handlePasskeyLogin = async () => {
    if (!passkeyAvailable) {
      message.warning(t("login.passkeyHttpsRequired"));
      return;
    }
    if (passkeyIpHost) {
      message.warning(t("apiErrors.WEBAUTHN_INVALID_DOMAIN"));
      return;
    }
    conditionalAbortRef.current?.abort();
    setLoading(true);
    try {
      const options = await authApi.passkeyLoginOptions();
      const credential = await webauthnGet(options);
      const res = await authApi.passkeyLoginVerify(credential);
      await finishLogin(res.access_token, res.user.locale);
    } catch (err) {
      if (isWebAuthnAbortError(err)) return;
      message.error(
        webauthnErrorMessage(err, t) ??
          apiErrorMessage(err, t("login.passkeyFailed"), t),
      );
    } finally {
      setLoading(false);
    }
  };

  if (isSsoPopup() && searchParams.get("oidc_error")) {
    return null;
  }

  const brandLockup = (
    <>
      <img
        src={publicUrl("logo_mark.svg")}
        alt=""
        className={styles.brandMark}
        draggable={false}
      />
      <span className={styles.brandWordmark}>
        <span className={styles.brandEn}>ZERON</span>
        <span className={styles.brandDiamond} aria-hidden="true" />
        <span className={styles.brandCn}>薪莫愁</span>
      </span>
    </>
  );

  const renderMfaForm = (challenge: MfaChallengeResponse) => {
    const methods = challenge.methods;
    const showTotp = methods.includes("totp");
    const showRecovery = methods.includes("recovery");
    const showPasskey = methods.includes("webauthn");
    const showCodeField =
      (mfaMode === "totp" && showTotp) ||
      (mfaMode === "recovery" && showRecovery);
    const codeLabel =
      mfaMode === "recovery" ? t("login.mfaRecovery") : t("login.mfaTotp");
    const codePlaceholder =
      mfaMode === "recovery"
        ? t("login.mfaRecoveryPlaceholder")
        : t("login.mfaTotpPlaceholder");

    return (
      <div className={styles.formStage}>
        <div className={styles.mobileBrand}>{brandLockup}</div>
        <h2 className={styles.title}>{t("login.mfaTitle")}</h2>
        {challenge.user_hint ? (
          <p className={styles.mfaHint}>{challenge.user_hint}</p>
        ) : null}
        <p className={styles.mfaHint}>{t(mfaHintKey(methods, mfaMode))}</p>

        {showCodeField ? (
          <>
            <div className={styles.fieldGroup}>
              <span className={styles.fieldLabel}>{codeLabel}</span>
              <div className={styles.fieldBeam}>
                <Input
                  prefix={
                    <Lock
                      size={15}
                      style={{ color: "rgba(148, 163, 184, 0.56)" }}
                    />
                  }
                  placeholder={codePlaceholder}
                  aria-label={codeLabel}
                  size="large"
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  onPressEnter={() => void handleMfaVerify()}
                  autoFocus
                  autoComplete="one-time-code"
                  className={styles.obsidianInput}
                />
              </div>
            </div>
            <Button
              type="primary"
              size="large"
              block
              loading={loading}
              onClick={() => void handleMfaVerify()}
              disabled={!mfaCode.trim()}
              className={styles.submitBtn}
            >
              {t("login.mfaVerify")}
            </Button>
          </>
        ) : null}

        {mfaMode === "passkey" && showPasskey ? (
          <Button
            type="primary"
            size="large"
            block
            icon={<Fingerprint size={17} />}
            loading={loading}
            onClick={() => void handleMfaPasskey()}
            className={styles.submitBtn}
          >
            {t("login.mfaUsePasskey")}
          </Button>
        ) : null}

        <div className={styles.secondaryStack}>
          {showTotp && mfaMode !== "totp" ? (
            <Button
              type="link"
              className={styles.linkBtn}
              onClick={() => setMfaMode("totp")}
            >
              {t("login.mfaUseTotp")}
            </Button>
          ) : null}
          {showRecovery && mfaMode !== "recovery" ? (
            <Button
              type="link"
              className={styles.linkBtn}
              onClick={() => setMfaMode("recovery")}
            >
              {t("login.mfaUseRecovery")}
            </Button>
          ) : null}
          {showPasskey && mfaMode !== "passkey" ? (
            <Button
              type="link"
              className={styles.linkBtn}
              icon={<Fingerprint size={15} />}
              onClick={() => setMfaMode("passkey")}
            >
              {t("login.mfaUsePasskey")}
            </Button>
          ) : null}
          {showPasskey && !passkeyAvailable ? (
            <p className={styles.noticeText}>
              {t("login.mfaPasskeyUnavailable")}
            </p>
          ) : null}
          <Button
            type="link"
            className={styles.linkBtn}
            onClick={clearMfaStep}
          >
            {t("login.mfaBack")}
          </Button>
        </div>
      </div>
    );
  };

  const hasSecondaryAuth =
    showCreateLocal ||
    providers.length > 0 ||
    (passwordlessLogin && passkeyAvailable && !passkeyIpHost);

  return (
    <ConfigProvider
      theme={{
        algorithm: antdTheme.darkAlgorithm,
        token: {
          colorPrimary: "#1677ff",
          colorBgContainer: "#0d121e",
          colorBgElevated: "#121827",
          colorBorder: "rgba(148, 197, 255, 0.16)",
          borderRadius: 9,
        },
      }}
    >
      <div className={styles.shell} data-testid="zeron-galaxy-login">
        {policy?.disable_setup_wizard && policy.bootstrap_pending ? (
          <div className={styles.policyBanner}>
            <Alert
              type="warning"
              showIcon
              message={t("managedSetup.loginPendingTitle")}
              description={t("managedSetup.loginPendingDesc")}
            />
          </div>
        ) : null}

        {/* LEFT: Full-bleed Construction-Site 3D Business Galaxy */}
        <section className={styles.galaxyStage}>
          <SiteGalaxyCanvas className={styles.galaxyCanvas} />
          <div className={styles.seamBeam} aria-hidden="true" />
          <div className={styles.brandCorner}>{brandLockup}</div>
        </section>

        {/* RIGHT: Ultra-clean Obsidian Login Atelier */}
        <section className={styles.atelier}>
          {mfaChallenge ? (
            renderMfaForm(mfaChallenge)
          ) : (
            <div className={styles.formStage}>
              <div className={styles.mobileBrand}>{brandLockup}</div>

              <h2 className={styles.title}>{t("login.title")}</h2>

              <div className={styles.fieldGroup}>
                <label className={styles.fieldLabel} htmlFor="zeron-login-user">
                  {t("login.username")}
                </label>
                <div className={styles.fieldBeam}>
                  <Input
                    id="zeron-login-user"
                    prefix={
                      <User
                        size={15}
                        style={{ color: "rgba(148, 163, 184, 0.56)" }}
                      />
                    }
                    placeholder={t("login.username")}
                    size="large"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    onPressEnter={() => void handleLogin()}
                    autoComplete={
                      passwordlessLogin ? "username webauthn" : "username"
                    }
                    name="username"
                    autoFocus
                    className={styles.obsidianInput}
                  />
                </div>
              </div>

              <div className={styles.fieldGroup}>
                <label className={styles.fieldLabel} htmlFor="zeron-login-pass">
                  {t("login.password")}
                </label>
                <div className={styles.fieldBeam}>
                  <Input.Password
                    id="zeron-login-pass"
                    prefix={
                      <Lock
                        size={15}
                        style={{ color: "rgba(148, 163, 184, 0.56)" }}
                      />
                    }
                    placeholder={t("login.password")}
                    size="large"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onPressEnter={() => void handleLogin()}
                    autoComplete="current-password"
                    name="password"
                    className={styles.obsidianInput}
                  />
                </div>
              </div>

              {ldap?.enabled ? (
                <p className={styles.ldapHint}>
                  {t("login.ldapHint", {
                    name: ldap.display_name.trim() || t("adminSso.ldap.kind"),
                  })}
                </p>
              ) : null}

              <div className={styles.captchaWrap}>
                <CaptchaField
                  ref={captchaRef}
                  config={captcha}
                  resetKey={captchaResetKey}
                  slideHint={t("login.slideHint")}
                  slideVerifiedLabel={t("login.slideVerified")}
                  unsupportedLabel={t("login.unsupportedCaptcha")}
                  onReadyChange={setCaptchaReady}
                />
              </div>

              <div className={styles.auxRow}>
                <Checkbox
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className={styles.rememberCheckbox}
                >
                  {t("login.remember")}
                </Checkbox>
                <button
                  type="button"
                  data-testid="login-forgot-password-toggle"
                  onClick={() => setShowForgotHelp(true)}
                  className={styles.forgotBtn}
                >
                  {t("login.forgotPassword", "忘记密码？")}
                </button>
              </div>

              <ForgotPasswordModal
                open={showForgotHelp}
                onClose={() => setShowForgotHelp(false)}
              />

              <Button
                type="primary"
                size="large"
                block
                loading={loading}
                onClick={() => void handleLogin()}
                disabled={!username || !password || !captchaReady}
                className={styles.submitBtn}
              >
                {t("login.submit")}
              </Button>

              {passwordlessLogin && (!passkeyAvailable || passkeyIpHost) ? (
                <p className={styles.noticeText}>
                  {passkeyIpHost
                    ? t("apiErrors.WEBAUTHN_INVALID_DOMAIN")
                    : t("login.passkeyHttpsRequired")}
                </p>
              ) : null}

              {hasSecondaryAuth ? (
                <>
                  <div className={styles.dividerRow}>{t("login.or")}</div>

                  <div className={styles.secondaryStack}>
                    {passwordlessLogin &&
                    passkeyAvailable &&
                    !passkeyIpHost ? (
                      <Button
                        size="large"
                        block
                        icon={<Fingerprint size={16} />}
                        loading={loading}
                        onClick={() => void handlePasskeyLogin()}
                        className={styles.secondaryBtn}
                      >
                        {t("login.passkeySignIn")}
                      </Button>
                    ) : null}

                    {showCreateLocal ? (
                      <Button
                        size="large"
                        block
                        data-testid="login-create-local"
                        loading={localLoading}
                        onClick={() => void handleLocalAccount()}
                        className={styles.secondaryBtn}
                      >
                        {t(
                          localAccountExists
                            ? "login.signInLocalAccount"
                            : "login.createLocalAccount",
                        )}
                      </Button>
                    ) : null}

                    {providers.length > 0 ? (
                      <div className={styles.ssoRow}>
                        {providers.map((provider) => (
                          <Button
                            key={provider.kind}
                            size="large"
                            block
                            icon={providerIcon(provider)}
                            loading={ssoLoadingKind === provider.kind}
                            onClick={() => void onSso(provider.kind)}
                            className={styles.secondaryBtn}
                          >
                            {t("login.oidcWith", {
                              name: providerLabel(provider, t),
                            })}
                          </Button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                </>
              ) : null}
            </div>
          )}
        </section>
      </div>
    </ConfigProvider>
  );
}
