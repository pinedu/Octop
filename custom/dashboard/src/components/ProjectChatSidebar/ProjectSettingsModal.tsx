import { useEffect, useState } from "react";
import { Button, Form, Input, Modal, Select, Switch } from "antd";
import { FolderOpen } from "lucide-react";
import type { OctopAgent } from "@/context/AgentContext";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import type { ProjectSummary } from "@custom/types/desktopWorkspace";

interface ProjectSettingsModalProps {
  project: ProjectSummary | null;
  agents: OctopAgent[];
  onClose: () => void;
}

export default function ProjectSettingsModal({
  project,
  agents,
  onClose,
}: ProjectSettingsModalProps) {
  const {
    isDesktopApp,
    isLocalSidecar,
    getBindingForCurrentDevice,
    rebindProjectFolder,
    updateProject,
  } = useProjectWorkspace();

  const [name, setName] = useState("");
  const [defaultAgentId, setDefaultAgentId] = useState<string | undefined>(
    undefined,
  );
  const [allowExecute, setAllowExecute] = useState(true);
  const [saving, setSaving] = useState(false);

  const binding = getBindingForCurrentDevice(project);

  useEffect(() => {
    if (!project) return;
    setName(project.name);
    setDefaultAgentId(project.default_agent_id ?? undefined);
    setAllowExecute(project.allow_execute);
  }, [project]);

  const handleSave = async () => {
    if (!project) return;
    const trimmed = name.trim();
    if (!trimmed) return;
    setSaving(true);
    try {
      await updateProject(project.project_id, {
        name: trimmed,
        default_agent_id: defaultAgentId ?? null,
        clear_default_agent: !defaultAgentId,
        allow_execute: allowExecute,
      });
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={Boolean(project)}
      title="项目空间设置"
      okText="保存"
      cancelText="取消"
      confirmLoading={saving}
      onOk={() => void handleSave()}
      onCancel={onClose}
      destroyOnClose
    >
      {project ? (
        <Form layout="vertical" style={{ marginTop: 12 }}>
          <Form.Item label="项目名称" required>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="输入项目名称"
              maxLength={120}
            />
          </Form.Item>

          <Form.Item label="本机关联文件夹">
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <Input
                value={binding?.local_path || "当前设备尚未绑定本地目录"}
                readOnly
              />
              {isDesktopApp || isLocalSidecar ? (
                <Button
                  icon={<FolderOpen size={14} />}
                  onClick={() => void rebindProjectFolder(project.project_id)}
                >
                  更改目录
                </Button>
              ) : null}
            </div>
          </Form.Item>

          <Form.Item
            label="默认专家"
            extra="在该项目下新建对话时将自动选用此专家（也可在对话中随时切换）。"
          >
            <Select
              allowClear
              placeholder="跟随当前选中专家"
              value={defaultAgentId}
              onChange={(val) => setDefaultAgentId(val)}
              options={agents.map((a) => ({
                label: a.name,
                value: a.agent_id,
              }))}
            />
          </Form.Item>

          <Form.Item
            label="允许在本机项目目录执行命令行"
            extra="开启后智能体与右侧 Studio 终端可在该文件夹内运行脚本与测试命令（受对话模式与人工审批保护）。"
          >
            <Switch checked={allowExecute} onChange={setAllowExecute} />
          </Form.Item>
        </Form>
      ) : null}
    </Modal>
  );
}
