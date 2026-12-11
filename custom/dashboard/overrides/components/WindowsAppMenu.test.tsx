import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DesktopChromeProvider } from "@/hooks/useDesktopChrome";
import {
  MAC_TITLEBAR_HEIGHT,
  WINDOWS_CAPTION_HEIGHT,
  WINDOW_CONTROLS_INSET,
  type DesktopChromeStyle,
} from "@/utils/desktopChrome";
import WindowsAppMenu from "./WindowsAppMenu";
import DesktopWindowDragBand from "./DesktopWindowDragBand";
import ZeronDesktopMenu from "@custom/components/ZeronDesktopMenu";

const state = vi.hoisted(() => {
  type MockUpdaterState = {
    phase: string;
    currentVersion: string;
    latestVersion: string | null;
    releaseTag: string | null;
    releaseNotes: string | null;
    progress: number | null;
    downloadedBytes: number;
    totalBytes: number;
    error: string | null;
    checkedAt: number | null;
    manual: boolean;
  };
  const zeronCommand = vi.fn(async () => ({ ok: true }));
  const octopInvoke = vi.fn(async () => undefined);
  const checkForUpdates = vi.fn(async () => null);
  const installAndRestart = vi.fn(async () => ({ ok: true }));
  const holder: {
    zeronCommand: typeof zeronCommand;
    octopInvoke: typeof octopInvoke;
    checkForUpdates: typeof checkForUpdates;
    installAndRestart: typeof installAndRestart;
    updaterState: MockUpdaterState | null;
    mode: "remote" | "local" | "none";
    fullscreen: boolean;
    updaterBridge: {
      getState: () => Promise<MockUpdaterState | null>;
      checkForUpdates: typeof checkForUpdates;
      installAndRestart: typeof installAndRestart;
      onStateChange: () => () => void;
    } | null;
  } = {
    zeronCommand,
    octopInvoke,
    checkForUpdates,
    installAndRestart,
    updaterState: null,
    mode: "remote",
    fullscreen: false,
    updaterBridge: null,
  };
  holder.updaterBridge = {
    getState: () => Promise.resolve(holder.updaterState),
    checkForUpdates,
    installAndRestart,
    onStateChange: () => () => {},
  };
  return holder;
});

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

vi.mock("@/hooks/useWindowFullscreen", () => ({
  useWindowFullscreen: () => state.fullscreen,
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
  getZeronUpdaterBridge: () =>
    state.mode !== "none" ? state.updaterBridge : null,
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
  default: () => <div data-testid="floating-linux-controls" />,
}));

afterEach(() => {
  state.mode = "remote";
  state.fullscreen = false;
  state.updaterState = null;
  state.zeronCommand.mockClear();
  state.octopInvoke.mockClear();
  state.checkForUpdates.mockClear();
  state.installAndRestart.mockClear();
  cleanup();
  delete document.documentElement.dataset.octopCaptionRow;
  document.documentElement.style.removeProperty("--octop-caption-row");
  document.getElementById("octop-chrome")?.remove();
});

async function renderChrome(chrome: DesktopChromeStyle | null) {
  const result = render(
    <DesktopChromeProvider value={chrome}>
      <DesktopWindowDragBand />
      <WindowsAppMenu />
    </DesktopChromeProvider>,
  );
  await act(async () => {
    await Promise.resolve();
  });
  return result;
}

describe("ZERON 无头桌面端壳层 (Frameless Chrome & Drag Band)", () => {
  it("Windows/Linux 下不渲染 32px 顶栏，清除 caption-row 并启用顶部隐形拖拽带", async () => {
    document.documentElement.dataset.octopCaptionRow = "";
    document.documentElement.style.setProperty("--octop-caption-row", "32px");

    const { container } = await renderChrome("windows");

    expect(screen.queryByTestId("zeron-desktop-titlebar")).toBeNull();
    expect(document.documentElement.dataset.octopCaptionRow).toBeUndefined();
    expect(
      document.documentElement.style.getPropertyValue("--octop-caption-row"),
    ).toBe("");
    expect(screen.getByTestId("floating-linux-controls")).toBeTruthy();

    const band = container.querySelector(".octop-shell-drag-band");
    expect(band).not.toBeNull();
    expect(band?.className).toContain("octop-desktop-drag");
    expect(band?.getAttribute("style")).toContain(
      `height: ${WINDOWS_CAPTION_HEIGHT}px`,
    );
    expect(band?.getAttribute("style")).toContain(
      `right: ${WINDOW_CONTROLS_INSET.windows}px`,
    );
  });

  it("macOS 下保留交通灯避让拖拽带且不渲染 Linux 悬浮按钮", async () => {
    const { container } = await renderChrome("mac");

    expect(screen.queryByTestId("floating-linux-controls")).toBeNull();
    const band = container.querySelector(".octop-shell-drag-band");
    expect(band).not.toBeNull();
    expect(band?.getAttribute("style")).toContain(
      `height: ${MAC_TITLEBAR_HEIGHT}px`,
    );
    expect(band?.getAttribute("style")).toContain(
      `left: ${WINDOW_CONTROLS_INSET.mac}px`,
    );
  });

  it("浏览器模式和全屏模式下不挂载拖拽带", async () => {
    const { container, rerender } = await renderChrome(null);
    expect(container.querySelector(".octop-shell-drag-band")).toBeNull();
    expect(screen.queryByTestId("floating-linux-controls")).toBeNull();

    state.fullscreen = true;
    rerender(
      <DesktopChromeProvider value="windows">
        <DesktopWindowDragBand />
        <WindowsAppMenu />
      </DesktopChromeProvider>,
    );
    expect(container.querySelector(".octop-shell-drag-band")).toBeNull();
  });
});

describe("ZERON 侧栏底部桌面菜单 (ZeronDesktopMenu)", () => {
  it("远程客户端模式下展示精简 C 端菜单并调用 windowCommand", async () => {
    state.mode = "remote";
    render(<ZeronDesktopMenu />);
    await act(async () => {
      await Promise.resolve();
    });

    fireEvent.click(screen.getByTestId("zeron-desktop-footer-menu"));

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

  it("自动更新就绪时显示角标并展示「重启并更新」入口", async () => {
    state.mode = "remote";
    state.updaterState = {
      phase: "ready",
      currentVersion: "0.1.0",
      latestVersion: "0.2.0",
      releaseTag: "fork-v0.2.0",
      releaseNotes: "",
      progress: 100,
      downloadedBytes: 100,
      totalBytes: 100,
      error: null,
      checkedAt: 1,
      manual: false,
    };
    render(<ZeronDesktopMenu />);
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByTestId("zeron-desktop-update-dot")).toBeTruthy();

    fireEvent.click(screen.getByTestId("zeron-desktop-footer-menu"));
    const restartItem = screen.getByRole("menuitem", { name: /重启并更新 v0\.2\.0/ });
    expect(restartItem).toBeTruthy();
    fireEvent.click(restartItem);
    expect(state.installAndRestart).toHaveBeenCalledTimes(1);
  });

  it("未就绪时提供「检查更新」并支持手动触发", async () => {
    state.mode = "local";
    render(<ZeronDesktopMenu />);
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.queryByTestId("zeron-desktop-update-dot")).toBeNull();
    fireEvent.click(screen.getByTestId("zeron-desktop-footer-menu"));
    fireEvent.click(screen.getByRole("menuitem", { name: /检查更新/ }));
    expect(state.checkForUpdates).toHaveBeenCalledTimes(1);
  });

  it("本地 Sidecar 模式下转发至 octopDesktop.windowsMenu 且隐藏切换服务器", async () => {
    state.mode = "local";
    render(<ZeronDesktopMenu />);
    await act(async () => {
      await Promise.resolve();
    });

    fireEvent.click(screen.getByTestId("zeron-desktop-footer-menu"));
    expect(screen.queryByRole("menuitem", { name: /切换服务器/ })).toBeNull();

    fireEvent.click(screen.getByRole("menuitem", { name: /关于 ZERON 薪莫愁/ }));
    expect(state.octopInvoke).toHaveBeenCalledWith("about");
  });

  it("按 Escape 关闭菜单，浏览器模式下不渲染入口按钮", async () => {
    state.mode = "remote";
    const { rerender } = render(<ZeronDesktopMenu />);
    await act(async () => {
      await Promise.resolve();
    });

    fireEvent.click(screen.getByTestId("zeron-desktop-footer-menu"));
    expect(screen.getByRole("menu")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();

    state.mode = "none";
    rerender(<ZeronDesktopMenu />);
    expect(screen.queryByTestId("zeron-desktop-footer-menu")).toBeNull();
  });
});
