import { forwardRef } from "react";
import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import ManagedLoginPage from "./index";

const policyState = vi.hoisted(() => ({
  disable_setup_wizard: false,
  bootstrap_pending: false,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, fallback?: string) =>
      typeof fallback === "string" ? fallback : key,
  }),
}));

vi.mock("@custom/api/platformPolicy", () => ({
  fetchPlatformPolicy: vi.fn(async () => ({ ...policyState })),
}));

vi.mock("@/api", () => ({
  clearAuthToken: vi.fn(),
  setAuthToken: vi.fn(),
  setRememberLoginPreference: vi.fn(),
}));

vi.mock("@/api/modules/auth", () => ({
  authApi: {
    getAuthStatus: vi.fn(async () => ({
      setup_required: false,
      local_account: false,
    })),
    getOauthStatus: vi.fn(async () => ({ providers: [] })),
    getLdapStatus: vi.fn(async () => ({ enabled: false, display_name: "" })),
    getPasskeyLoginStatus: vi.fn(async () => ({ passwordless_login: false })),
    getCaptcha: vi.fn(async () => ({ provider: "slider" })),
    login: vi.fn(),
  },
  isMfaChallenge: () => false,
}));

vi.mock("@/api/desktopSession", () => ({
  desktopLocalAutoLoginHeld: () => true,
  isLocalDesktopUser: () => false,
  releaseDesktopLocalAutoLogin: vi.fn(),
  renewDesktopSession: vi.fn(async () => null),
}));

vi.mock("@/utils/locale", () => ({
  applyGuestLocale: vi.fn(async () => undefined),
  applyUserLocale: vi.fn(async () => "zh"),
}));

vi.mock("@/i18n", () => ({
  refreshServerLabels: vi.fn(async () => undefined),
}));

vi.mock("@/utils/webauthn", () => ({
  isConditionalMediationAvailable: vi.fn(async () => false),
  isWebAuthnAbortError: () => false,
  isWebAuthnAvailable: () => false,
  isWebAuthnIpHost: () => false,
  webauthnErrorMessage: () => null,
  webauthnGet: vi.fn(),
  webauthnGetConditional: vi.fn(),
}));

vi.mock("@/utils/desktopBridge", () => ({
  isDesktopShell: () => false,
}));

vi.mock("@/utils/ssoPopup", () => ({
  isSsoPopup: () => false,
  isSsoPopupMessage: () => false,
  notifySsoOpener: () => false,
  openSsoPopup: () => null,
}));

vi.mock("@/pages/Login/CaptchaField", () => ({
  default: forwardRef(function MockCaptchaField(_props, _ref) {
    return <div data-testid="mock-captcha-field" />;
  }),
}));

vi.mock("@/pages/Login/ForgotPasswordModal", () => ({
  default: () => null,
}));

afterEach(() => {
  policyState.disable_setup_wizard = false;
  policyState.bootstrap_pending = false;
  cleanup();
  delete document.documentElement.dataset.zeronLoginDark;
});

async function renderLogin() {
  const result = render(
    <MemoryRouter initialEntries={["/login"]}>
      <ManagedLoginPage />
    </MemoryRouter>,
  );
  await act(async () => {
    await Promise.resolve();
  });
  return result;
}

describe("ZERON 方案 A 工地业务星系无头登录页", () => {
  it("渲染 3D 工地业务星系画布、品牌标识与极简登录表单，且不含已移除的冗余文字", async () => {
    const { unmount } = await renderLogin();

    expect(screen.getByTestId("zeron-galaxy-login")).toBeTruthy();
    expect(screen.getByTestId("zeron-site-galaxy")).toBeTruthy();
    expect(screen.getByTestId("mock-captcha-field")).toBeTruthy();
    expect(screen.getByTestId("login-forgot-password-toggle")).toBeTruthy();
    expect(document.documentElement.dataset.zeronLoginDark).toBe("");

    // Confirm all 4 user-excluded chrome/copy regions are completely absent
    expect(screen.queryByText(/HOVER NODE|MOVE TO ORBIT/i)).toBeNull();
    expect(screen.queryByText(/工程现场，智联闭环|AEC SITE GALAXY/i)).toBeNull();
    expect(screen.queryByText(/ai\.zeron\.enterprise|v0\.1\.0/i)).toBeNull();
    expect(screen.queryByText(/中\s*\/\s*EN/)).toBeNull();

    unmount();
    expect(document.documentElement.dataset.zeronLoginDark).toBeUndefined();
  });

  it("在运维尚未完成初始管理员预置时展示提醒横幅", async () => {
    policyState.disable_setup_wizard = true;
    policyState.bootstrap_pending = true;

    await renderLogin();

    expect(screen.getByText("managedSetup.loginPendingTitle")).toBeTruthy();
    expect(screen.getByText("managedSetup.loginPendingDesc")).toBeTruthy();
  });
});
