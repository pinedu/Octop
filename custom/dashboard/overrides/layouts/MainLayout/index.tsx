import UpstreamMainLayout from "@upstream/layouts/MainLayout/index.tsx";
import { ProjectWorkspaceProvider } from "@custom/context/ProjectWorkspaceContext";

export default function MainLayout() {
  return (
    <ProjectWorkspaceProvider>
      <UpstreamMainLayout />
    </ProjectWorkspaceProvider>
  );
}
