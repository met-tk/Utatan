import type { ExpressionLaneKey, KanaProject } from "./types";

export type AiDriverId = "api" | "antigravity" | "codex" | "acp";
export type AiApiProtocol = "openai_compat" | "anthropic" | "gemini";
export type AiTransactionSource =
  | "api"
  | "antigravity"
  | "codex"
  | "acp"
  | "external_mcp";

export interface WorkspaceSelection {
  selected_note_ids: string[];
  active_slot_id: string | null;
  playhead_tick: number;
  play_range_enabled: boolean;
  play_range_start: number;
  play_range_end: number;
  loop_enabled: boolean;
  metronome_enabled: boolean;
  backing_muted: boolean;
  backing_offset_ms: number;
}

export interface UiThemeSnapshot {
  theme: string;
  accent: string;
  accent_soft: string;
  accent_glow: string;
  is_light: boolean;
  show_tooltips: boolean;
}

export interface ToolExecutionRecord {
  id: string;
  tool_name: string;
  title: string;
  summary: string;
  category: string;
  status: "running" | "success" | "ok" | "error" | "denied" | string;
  args_preview: string;
  result_preview: string;
  affected_track_ids: string[];
  affected_range_ticks: [number, number] | null;
  started_at: number | string;
  finished_at: number | string | null;
  error: string | null;
}

export interface AiTransactionRecord {
  id: string;
  session_id: string;
  turn_id: string;
  source: AiTransactionSource;
  title: string;
  summary: string;
  steps: ToolExecutionRecord[];
  affected_track_ids: string[];
  affected_range_ticks: [number, number] | null;
  created_at: number | string;
  reverted: boolean;
}

export interface PendingApproval {
  id: string;
  session_id: string;
  tool_name: string;
  reason: string;
  args_preview: string;
  created_at: number | string;
  resolved: boolean;
  approved: boolean | null;
}

export interface LocalHarnessInfo {
  id: string;
  name?: string;
  available: boolean;
  path: string | null;
  version: string | null;
  error?: string | null;
}

export interface AiApiDriverConfig {
  protocol: AiApiProtocol;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_masked: string;
  temperature?: number;
  max_tokens?: number;
}

export interface AiCustomAcpConfig {
  command: string;
  args: string[];
}

export interface AiConfigState {
  active_driver: AiDriverId;
  api: AiApiDriverConfig;
  antigravity_path: string;
  antigravity_model?: string;
  codex_path: string;
  codex_model: string;
  acp: AiCustomAcpConfig;
  acp_model?: string;
  external_mcp_enabled: boolean;
  read_only_mode: boolean;
}

export type AiConfigPublic = AiConfigState;

export interface AiConfigUpdatePayload {
  active_driver?: AiDriverId;
  api?: {
    protocol?: AiApiProtocol;
    base_url?: string;
    model?: string;
    api_key?: string | null;
    clear_api_key?: boolean;
    temperature?: number;
    max_tokens?: number;
  };
  antigravity_path?: string;
  antigravity_model?: string;
  codex_path?: string;
  codex_model?: string;
  acp?: {
    command?: string;
    args?: string[];
  };
  acp_model?: string;
  external_mcp_enabled?: boolean;
  read_only_mode?: boolean;
}

export type AiConfigUpdatePatch = AiConfigUpdatePayload;

export interface AiModelOption {
  id: string;
  name: string;
  description?: string;
  is_default?: boolean;
}

export interface AiModelCatalogResponse {
  driver: AiDriverId;
  current_model: string;
  default_model: string;
  models: AiModelOption[];
  source: "live" | "config" | "fallback";
  error?: string | null;
}

export interface AiStatusResponse {
  ws_connected: boolean;
  project_id: string | null;
  project_name: string;
  active_track_id: string | null;
  active_track_name: string;
  active_driver: AiDriverId;
  external_mcp_enabled: boolean;
  read_only_mode: boolean;
  mcp_url: string;
  harnesses: Record<string, LocalHarnessInfo>;
  theme: UiThemeSnapshot | null;
  selection?: WorkspaceSelection | null;
  running_session_id?: string | null;
}

export interface AiMcpSnippetsResponse {
  mcp_url: string;
  token_masked?: string;
  stdio_command?: string;
  snippets: {
    antigravity: string;
    codex: string;
    generic: string;
  };
}

export interface AiChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  thinking?: string;
  turn_id?: string | null;
  created_at: number | string;
  status?: "streaming" | "done" | "cancelled" | "error";
  error?: string | null;
  context_hint?: string | null;
  tools?: ToolExecutionRecord[];
  transaction_ids?: string[];
}

export interface AiSessionSummary {
  id: string;
  title: string;
  driver: AiDriverId;
  created_at: number | string;
  updated_at: number | string;
  message_count: number;
  running: boolean;
}

export interface AiSessionDetail extends AiSessionSummary {
  messages: AiChatMessage[];
  pending_approvals: PendingApproval[];
}

export interface AiEventEnvelope {
  type: string;
  session_id: string | null;
  turn_id: string | null;
  payload: Record<string, unknown>;
  timestamp: number | string;
}

export type AiUiCommand =
  | {
      command: "focus_range";
      track_id?: string | null;
      start_tick: number;
      end_tick?: number | null;
      note_ids?: string[];
      highlight?: boolean;
    }
  | {
      command: "play_range";
      start_tick: number;
      end_tick: number;
      loop?: boolean;
      transient?: boolean;
      lock_range?: boolean;
    }
  | {
      command: "toggle_play";
      mode?: "play" | "pause" | "toggle_play";
      playing?: boolean | null;
      playhead_tick?: number | null;
    }
  | {
      command: "set_transport";
      sub_action?: "set_loop" | "set_range" | "set_metronome" | "set_backing_mix";
      enabled?: boolean | null;
      start_tick?: number | null;
      end_tick?: number | null;
      playhead_tick?: number | null;
      loop_enabled?: boolean | null;
      play_range_enabled?: boolean | null;
      play_range_start?: number | null;
      play_range_end?: number | null;
      metronome_enabled?: boolean | null;
      backing_muted?: boolean | null;
      backing_offset_ms?: number | null;
    }
  | {
      command: "set_view";
      sub_action?: "toggle_panels" | "set_curve_lanes";
      show_curves?: boolean | null;
      show_velocity?: boolean | null;
      show_pitch_overlay?: boolean | null;
      show_phonemes?: boolean | null;
      show_tracks?: boolean | null;
      track_dock_open?: boolean | null;
      show_slots?: boolean | null;
      deck_open?: boolean | null;
      spotlight?: boolean | null;
      active_curve_channel?: ExpressionLaneKey | null;
      visible_curve_channels?: ExpressionLaneKey[] | null;
      active_curve_lanes?: ExpressionLaneKey[] | null;
    }
  | {
      command: "request_save_confirmation";
      save_kind?: "in_place" | "utatan" | "export" | string;
      reason?: string;
      project_name?: string;
      can_in_place_patch?: boolean;
      suggested_action?: "in_place" | "utatan" | "export" | string;
      suggested_engine?: string | null;
      target_engine?: string | null;
    };

export interface AiWsApplyTransactionMsg {
  type: "apply_transaction";
  request_id?: string;
  tx_id: string;
  title: string;
  summary?: string;
  project: KanaProject;
  affected_track_ids?: string[];
  affected_range_ticks?: [number, number] | null;
  realign_track_ids?: string[];
  transaction?: AiTransactionRecord;
}

export interface AiWsRevertTransactionMsg {
  type: "revert_transaction";
  request_id?: string;
  tx_id: string;
  mode?: "checkpoint" | "single" | "redo" | string;
  reverted_tx_ids?: string[];
  restored_tx_ids?: string[];
  project: KanaProject;
  affected_track_ids?: string[];
}

export interface AiWsUiCommandMsg {
  type: "ui_command";
  request_id?: string;
  payload?: AiUiCommand;
  command?: string;
  [key: string]: unknown;
}

export type AiWsServerMessage =
  | AiWsApplyTransactionMsg
  | AiWsRevertTransactionMsg
  | AiWsUiCommandMsg
  | { type: "pong" | "state_ack"; [key: string]: unknown };
