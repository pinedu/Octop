import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DesktopUpdateState } from "@custom/types/desktopWorkspace";
import DesktopUpdateToast from "./index";

const state = vi.hoisted(() => {
  const checkForUpdates = vi.fn(async () => null);
  const installAndRestart = vi.fn(async () => ({ ok: true }));
  const holder = {
    available: true,
    initialState: null as DesktopUpdateState | null,
    listener: null as ((next: DesktopUpdateState) => void) | null,
    checkForUpdates,
    installAndRestart,
    bridge: null as {
      getState: () => Promise<DesktopUpdateState | null>;
      checkForUpdates: typeof checkForUpdates;
      installAndRestart: typeof installAndRestart;
      onStateChange: (cb: (next: DesktopUpdateState) => void) => () => void;
    } | null,
  };
  holder.bridge = {
    getState: () => Promise.resolve(holder.initialState),
    checkForUpdates,
    installAndRestart,
    onStateChange: (cb: (next: DesktopUpdateState) => void) => {
      holder.listener = cb;
      return () => {
        holder.listener = null;
      };
    },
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

vi.mock("@custom/types/desktopWorkspace", () => ({
  getZeronUpdaterBridge: () => (state.available ? state.bridge : null),
}));

afterEach(() => {
  state.available = true;
  state.initialState = null;
  state.listener = null;
  state.checkForUpdates.mockClear();
  state.installAndRestart.mockClear();
  cleanup();
});

function makeState(patch: Partial<DesktopUpdateState>): DesktopUpdateState {
  return {
    phase: "idle",
    currentVersion: "0.1.0",
    latestVersion: null,
    releaseTag: null,
    releaseNotes: null,
    progress: null,
    downloadedBytes: 0,
    totalBytes: 0,
    error: null,
    checkedAt: 1000,
    manual: false,
    ...patch,
  };
}

describe("DesktopUpdateToast", () => {
  it("浏览器环境或后台静默空闲态不渲染提示条", async () => {
    state.available = false;
    render(<DesktopUpdateToast />);
    expect(screen.queryByTestId("zeron-desktop-update-toast")).toBeNull();
    cleanup();

    state.available = true;
    state.initialState = makeState({ phase: "downloading", latestVersion: "0.2.0", manual: false });
    render(<DesktopUpdateToast />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("zeron-desktop-update-toast")).toBeNull();
  });

  it("后台下载校验就绪后弹出「重启并更新」，点击触发静默重启安装", async () => {
    state.initialState = makeState({ phase: "idle" });
    render(<DesktopUpdateToast />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("zeron-desktop-update-toast")).toBeNull();

    act(() => {
      state.listener?.(
        makeState({
          phase: "ready",
          latestVersion: "0.2.0",
          releaseTag: "fork-v0.2.0",
          progress: 100,
          manual: false,
        }),
      );
    });

    expect(screen.getByTestId("zeron-desktop-update-toast")).toBeTruthy();
    expect(screen.getByText(/新版本 v0\.2\.0 已就绪/)).toBeTruthy();

    fireEvent.click(screen.getByTestId("zeron-desktop-restart-update-btn"));
    expect(state.installAndRestart).toHaveBeenCalledTimes(1);
  });

  it("点击「稍后」可关闭当前版本的就绪提示", async () => {
    state.initialState = makeState({
      phase: "ready",
      latestVersion: "0.2.0",
      releaseTag: "fork-v0.2.0",
    });
    render(<DesktopUpdateToast />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByTestId("zeron-desktop-update-toast")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "稍后" }));
    expect(screen.queryByTestId("zeron-desktop-update-toast")).toBeNull();
  });

  it("手动检查失败时显示诊断信息与重试按钮", async () => {
    state.initialState = makeState({
      phase: "error",
      error: "服务端尚未配置私有仓库访问令牌",
      manual: true,
    });
    render(<DesktopUpdateToast />);
    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByText(/检查更新失败/)).toBeTruthy();
    expect(screen.getByText(/服务端尚未配置私有仓库访问令牌/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /重试/ }));
    expect(state.checkForUpdates).toHaveBeenCalledTimes(1);
  });
});
