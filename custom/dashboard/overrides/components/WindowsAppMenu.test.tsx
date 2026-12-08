import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DesktopChromeProvider } from "@/hooks/useDesktopChrome";
import type { DesktopChromeStyle } from "@/utils/desktopChrome";
import WindowsAppMenu from "./WindowsAppMenu";

const state = vi.hoisted(() => ({
  zeronCommand: vi.fn(async () => ({ ok: true })),
  octopInvoke: vi.fn(async () => undefined),
  mode: "remote" as "remote" | "local" | "none",
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (
      _key: string,
      fallback?: string,
      vars?: Record<string, string>,
    ): string => {
      let text = typeof fallback === "string" ? fallback : _key;
      if (vars) {
        for (const [k, v] of Object.entries(vars)) {
          text = text.replace(`{{${k}}}`, v);
        }
      }
      return text;
    },
  }),
}));

vi.mock("@custom/boot", () => ({
  DEFAULT_ZERON_BRANDING: {
    product_name: "ZERON 薪莫愁",
    short_name: "ZERON",
    primary_color: "#1677ff",
    self_update_managed: true,
    fork_version: "0.1.0",
  },
  getZeronBranding: vi.fn(async () => ({
    product_name: "ZERON 薪莫愁",
    short_name: "ZERON",
    primary_color: "#1677ff",
    self_update_managed: true,
    fork_version: "0.1.0",
  })),
}));

vi.mock("@custom/types/desktopWorkspace", () => ({
  getZeronDesktopBridge: () =>
    state.mode === "remote"
      ? {
          isDesktop: true,
          mode: "remote",
          windowCommand: state.zeronCommand,
        }
      : null,
}));

vi.mock("@/utils/desktopBridge", () => ({
  isDesktopShell: () => state.mode === "local",
  getDesktopBridge: () =>
    state.mode === "local"
      ? {
          windowsMenu: {
            model: vi.fn(async () => null),
            invoke: state.octopInvoke,
          },
        }
      : null,
}));

vi.mock("@/components/LinuxWindowControls", () => ({
  default: () => null,
}));

afterEach(() => {
  state.mode = "remote";
  state.zeronCommand.mockClear();
  state.octopInvoke.mockClear();
  cleanup();
  delete document.documentElement.dataset.octopCaptionRow;
  document.documentElement.style.removeProperty("--octop-caption-row");
  document.getElementById("octop-chrome")?.remove();
});

async function renderBar(chrome: DesktopChromeStyle | null) {
  const result = render(
    <DesktopChromeProvider value={chrome}>
      <WindowsAppMenu />
    </DesktopChromeProvider>,
  );
  await act(async () => {
    await Promise.resolve();
  });
  return result;
}

describe("ZERON 极简桌面顶栏 (WindowsAppMenu overlay)", () => {
  it("仅渲染单个品牌微菜单，不暴露技术性菜单栏", async () => {
    await renderBar("windows");

    const bar = screen.getByTestId("zeron-desktop-titlebar");
    expect(bar.className).toContain("octop-desktop-drag");
    expect(document.documentElement.dataset.octopCaptionRow).toBe("");
    expect(
      document.documentElement.style.getPropertyValue("--octop-caption-row"),
    ).toBe("32px");

    const menuitems = screen.getAllByRole("menuitem");
    expect(menuitems).toHaveLength(1);
    expect(menuitems[0].textContent).toContain("ZERON 薪莫愁");

    expect(screen.queryByText("编辑")).toBeNull();
    expect(screen.queryByText("Edit")).toBeNull();
    expect(screen.queryByText("视图")).toBeNull();
    expect(screen.queryByText("View")).toBeNull();
    expect(screen.queryByText("开发者工具")).toBeNull();
  });

  it("远程客户端模式下展示精简 C 端菜单并调用 windowCommand", async () => {
    state.mode = "remote";
    await renderBar("windows");

    fireEvent.click(screen.getByRole("menuitem", { name: /ZERON 薪莫愁/ }));

    expect(screen.getByRole("menuitem", { name: /刷新页面/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /切换服务器/ })).toBeTruthy();
    expect(
      screen.getByRole("menuitem", { name: /关于 ZERON 薪莫愁/ }),
    ).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /退出/ })).toBeTruthy();
    expect(screen.queryByText(/开发者工具|强制重新加载/)).toBeNull();

    fireEvent.click(screen.getByRole("menuitem", { name: /切换服务器/ }));
    expect(state.zeronCommand).toHaveBeenCalledWith("switch-server");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("本地 Sidecar 模式下展示精简菜单并转发至 octopDesktop.windowsMenu", async () => {
    state.mode = "local";
    await renderBar("windows");

    fireEvent.click(screen.getByRole("menuitem", { name: /ZERON 薪莫愁/ }));

    expect(screen.getByRole("menuitem", { name: /刷新页面/ })).toBeTruthy();
    expect(
      screen.getByRole("menuitem", { name: /关于 ZERON 薪莫愁/ }),
    ).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /退出/ })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: /切换服务器/ })).toBeNull();

    fireEvent.click(screen.getByRole("menuitem", { name: /关于 ZERON 薪莫愁/ }));
    expect(state.octopInvoke).toHaveBeenCalledWith("about");
  });

  it("按 Escape 关闭菜单", async () => {
    await renderBar("windows");
    fireEvent.click(screen.getByRole("menuitem", { name: /ZERON 薪莫愁/ }));
    expect(screen.getByRole("menu")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("macOS 和浏览器模式下不渲染 Windows 顶栏", async () => {
    const { rerender } = await renderBar("mac");
    expect(screen.queryByTestId("zeron-desktop-titlebar")).toBeNull();
    expect(document.documentElement.dataset.octopCaptionRow).toBeUndefined();

    rerender(
      <DesktopChromeProvider value={null}>
        <WindowsAppMenu />
      </DesktopChromeProvider>,
    );
    expect(screen.queryByTestId("zeron-desktop-titlebar")).toBeNull();
  });
});
