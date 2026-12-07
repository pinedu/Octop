import { request } from "@/api/request";

export interface QxbConnectorStatus {
  kind: string;
  display_name: string;
  endpoint: string;
  exists: boolean;
  configured: boolean;
  status: string;
  default_open: boolean;
  instance_id: string | null;
  mcp_server_name: string | null;
  token_masked: string;
  tool_count?: number;
  synced_workspaces?: number;
}

export interface QxbTokenSavePayload {
  token: string;
  verify?: boolean;
  default_open?: boolean;
}

export const qxbConnectorApi = {
  getStatus(): Promise<QxbConnectorStatus> {
    return request<QxbConnectorStatus>("/ext/qxb/status");
  },

  saveToken(payload: QxbTokenSavePayload): Promise<QxbConnectorStatus> {
    return request<QxbConnectorStatus>("/ext/qxb/token", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
