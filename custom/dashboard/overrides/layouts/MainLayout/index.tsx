import UpstreamMainLayout from "@upstream/layouts/MainLayout/index.tsx";
import DesktopUpdateToast from "@custom/components/DesktopUpdateToast";
import { ProjectWorkspaceProvider } from "@custom/context/ProjectWorkspaceContext";

export default function MainLayout() {
  return (
    <ProjectWorkspaceProvider>
      <UpstreamMainLayout />
      <DesktopUpdateToast />
    </ProjectWorkspaceProvider>
  );
}
