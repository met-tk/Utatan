import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  cancelAiTurnApi,
  createAiSessionApi,
  deleteAiSessionApi,
  dispatchAiUiCommandApi,
  getAiConfigApi,
  getAiMcpSnippetApi,
  getAiModelsApi,
  getAiSessionApi,
  getAiStatusApi,
  listAiSessionsApi,
  listAiTransactionsApi,
  redoAiTransactionApi,
  resolveAiApprovalApi,
  revertAiTransactionApi,
  sendAiMessageApi,
  subscribeAiEvents,
  updateAiConfigApi,
} from "../aiApi";
import {
  applyAiThemeToDocument,
  openAiSyncChannel,
  type AiThemeState,
  type AiWindowSyncMessage,
  type AiWorkspaceContextHint,
} from "../aiSync";
import type {
  AiApiProtocol,
  AiChatMessage,
  AiConfigState,
  AiConfigUpdatePayload,
  AiDriverId,
  AiEventEnvelope,
  AiMcpSnippetsResponse,
  AiModelCatalogResponse,
  AiSessionDetail,
  AiSessionSummary,
  AiStatusResponse,
  AiTransactionRecord,
  PendingApproval,
  ToolExecutionRecord,
} from "../aiTypes";
import { hasNativeWindowDrag, isStandaloneAiShell } from "../api";
import {
  SUPPORTED_UI_LANGUAGES,
  normalizeUiLanguage,
  setUiLanguage,
  t as translate,
  useI18n,
  type TranslateParams,
} from "../i18n";
import type { AiWindowPrefs } from "../types";
import {
  IconAiStudio,
  IconAlertCircle,
  IconCheck,
  IconCheckpoint,
  IconChevron,
  IconClipboard,
  IconContextLink,
  IconCornerGrip,
  IconCpuDriver,
  IconEye,
  IconEyeOff,
  IconFocusTarget,
  IconGrip,
  IconHistoryClock,
  IconKey,
  IconMcpBridge,
  IconPin,
  IconPlay,
  IconPlus,
  IconRefresh,
  IconRollToggle,
  IconSaveDisk,
  IconSend,
  IconShieldGuard,
  IconSliders,
  IconStepRestore,
  IconStepRevert,
  IconStop,
  IconThinking,
  IconToolNode,
  IconTranslucent,
  IconTrash,
  IconWinClose,
} from "./Icons";
import { StudioTooltip } from "./StudioTooltip";
import "./AiChatWindow.css";

export interface StandaloneAiAppProps {
  embedded?: boolean;
  floatingPrefs?: AiWindowPrefs | null;
  onFloatingPrefsChange?: (next: AiWindowPrefs) => void;
  onCloseEmbedded?: () => void;
  onRequestSaveFromEmbedded?: () => void;
  onRunningStateChange?: (running: boolean, statusLine: string) => void;
  externalContextHint?: AiWorkspaceContextHint | null;
}

type DrawerTab = "driver" | "mcp" | "history";
type SnippetTab = "antigravity" | "codex" | "generic";
type EmbeddedResizeAxis = "e" | "s" | "se";

const ALL_RESIZE_EDGES = [
  "top",
  "bottom",
  "left",
  "right",
  "top-left",
  "top-right",
  "bottom-left",
  "bottom-right",
] as const;

const COLLAPSED_RESIZE_EDGES = ["left", "right"] as const;

const DEFAULT_EXPANDED_HEIGHT = 620;
const OPACITY_TRANSLUCENT_IDLE = 0.62;
const OPACITY_TRANSLUCENT_FOCUSED = 0.84;
const OPACITY_TRANSLUCENT_HOVER = 0.96;

const EMBED_STORAGE_KEY = "utatan_ai_window_v1";
const EMBED_MIN_W = 330;
const EMBED_MAX_W = 760;
const EMBED_MIN_H = 300;
const EMBED_MAX_H = 880;
const EMBED_DEFAULT_W = 410;
const EMBED_DEFAULT_H = 600;
const EMBED_COLLAPSED_H = 42;

const INITIAL_THEME: AiThemeState = {
  theme: "obsidian",
  accent: "#2DD4BF",
  accent_soft: "rgba(45, 212, 191, 0.14)",
  accent_glow: "rgba(45, 212, 191, 0.42)",
  is_light: false,
  show_tooltips: true,
};

const INITIAL_CONFIG: AiConfigState = {
  active_driver: "api",
  api: {
    protocol: "openai_compat",
    base_url: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
    has_api_key: false,
    api_key_masked: "",
  },
  antigravity_path: "",
  antigravity_model: "",
  codex_path: "",
  codex_model: "",
  acp: {
    command: "",
    args: [],
  },
  acp_model: "",
  external_mcp_enabled: true,
  read_only_mode: false,
};

const DRIVER_META: Record<AiDriverId, { short: string; labelKey: string; descKey: string }> = {
  api: { short: "API", labelKey: "ai.driver.api.label", descKey: "ai.driver.api.desc" },
  antigravity: {
    short: "AGY",
    labelKey: "ai.driver.antigravity.label",
    descKey: "ai.driver.antigravity.desc",
  },
  codex: { short: "CDX", labelKey: "ai.driver.codex.label", descKey: "ai.driver.codex.desc" },
  acp: { short: "ACP", labelKey: "ai.driver.acp.label", descKey: "ai.driver.acp.desc" },
};

const SOURCE_LABELS: Record<string, string> = {
  api: "API",
  antigravity: "AGY",
  codex: "CDX",
  acp: "ACP",
  external_mcp: "MCP",
};

const QUICK_PROMPTS: ReadonlyArray<{ labelKey: string; promptKey: string }> = [
  { labelKey: "ai.quick.structure.label", promptKey: "ai.quick.structure.prompt" },
  { labelKey: "ai.quick.alignment.label", promptKey: "ai.quick.alignment.prompt" },
  { labelKey: "ai.quick.expression.label", promptKey: "ai.quick.expression.prompt" },
];

type LiveStatusState =
  | { kind: "key"; key: string; params?: TranslateParams }
  | { kind: "driver"; driver: AiDriverId }
  | { kind: "raw"; text: string };

const CHECKPOINT_CONFLICT_RE =
  /checkpoint|conflict|subsequent|dependent|\u51b2\u7a81|\u540e\u7eed|\u68c0\u67e5\u70b9|\u7af6\u5408|\u5f8c\u7d9a|\u30c1\u30a7\u30c3\u30af\u30dd\u30a4\u30f3\u30c8/i;

function syncUiLanguageFromTheme(theme: unknown): void {
  if (!theme || typeof theme !== "object") return;
  const normalized = normalizeUiLanguage((theme as { ui_language?: unknown }).ui_language);
  if (normalized) {
    setUiLanguage(normalized, { broadcast: false, persistStandalone: false });
  }
}

function clampNum(val: number, min: number, max: number): number {
  if (max < min) return min;
  return Math.max(min, Math.min(max, val));
}

function getViewportSize(): { vw: number; vh: number } {
  if (typeof window === "undefined") return { vw: 1280, vh: 720 };
  return {
    vw: Math.max(360, window.innerWidth || 1280),
    vh: Math.max(300, window.innerHeight || 720),
  };
}

function clampEmbedGeometry(prefs: AiWindowPrefs, vw: number, vh: number): AiWindowPrefs {
  const maxW = Math.max(EMBED_MIN_W, Math.min(EMBED_MAX_W, vw - 24));
  const maxH = Math.max(EMBED_MIN_H, Math.min(EMBED_MAX_H, vh - 56));
  const width = clampNum(Math.round(prefs.width), EMBED_MIN_W, maxW);
  const height = clampNum(Math.round(prefs.height), EMBED_MIN_H, maxH);
  const visH = prefs.collapsed ? EMBED_COLLAPSED_H : height;
  const minX = 12;
  const maxX = Math.max(minX, vw - width - 12);
  const minY = Math.min(46, Math.max(12, vh - visH - 12));
  const maxY = Math.max(minY, vh - visH - 12);
  return {
    ...prefs,
    x: clampNum(Math.round(prefs.x), minX, maxX),
    y: clampNum(Math.round(prefs.y), minY, maxY),
    width,
    height,
  };
}

function loadInitialEmbedPrefs(external?: AiWindowPrefs | null): AiWindowPrefs {
  const { vw, vh } = getViewportSize();
  const fallback: AiWindowPrefs = {
    x: vw - EMBED_DEFAULT_W - 22,
    y: 52,
    width: EMBED_DEFAULT_W,
    height: Math.min(EMBED_DEFAULT_H, vh - 76),
    collapsed: false,
    translucent: false,
    onTop: true,
  };
  if (external) {
    return clampEmbedGeometry(
      {
        x: Number.isFinite(external.x) ? external.x : fallback.x,
        y: Number.isFinite(external.y) ? external.y : fallback.y,
        width: Number.isFinite(external.width) ? external.width : fallback.width,
        height: Number.isFinite(external.height) ? external.height : fallback.height,
        collapsed: Boolean(external.collapsed),
        translucent: Boolean(external.translucent),
        onTop: external.onTop ?? true,
      },
      vw,
      vh
    );
  }
  try {
    const raw = window.localStorage.getItem(EMBED_STORAGE_KEY);
    if (raw) {
      const p = JSON.parse(raw) as Partial<AiWindowPrefs>;
      return clampEmbedGeometry(
        {
          x: typeof p.x === "number" && Number.isFinite(p.x) ? p.x : fallback.x,
          y: typeof p.y === "number" && Number.isFinite(p.y) ? p.y : fallback.y,
          width: typeof p.width === "number" && Number.isFinite(p.width) ? p.width : fallback.width,
          height:
            typeof p.height === "number" && Number.isFinite(p.height) ? p.height : fallback.height,
          collapsed: Boolean(p.collapsed),
          translucent: Boolean(p.translucent),
          onTop: p.onTop ?? true,
        },
        vw,
        vh
      );
    }
  } catch {
    // Ignore storage errors
  }
  return clampEmbedGeometry(fallback, vw, vh);
}

function formatTickRangeLabel(range: [number, number] | null | undefined, tpq = 480): string | null {
  if (!range || range.length < 2) return null;
  const [s, e] = range;
  if (!Number.isFinite(s) || !Number.isFinite(e)) return null;
  const ticksPerBar = tpq * 4;
  const b1 = Math.floor(Math.max(0, s) / ticksPerBar) + 1;
  const b2 = Math.floor(Math.max(0, Math.max(s, e - 1)) / ticksPerBar) + 1;
  return b1 === b2 ? `M${b1}` : `M${b1}-M${b2}`;
}

function formatShortTime(ts: number | string | undefined): string {
  if (ts === undefined || ts === null) return "";
  const ms =
    typeof ts === "number" ? (ts < 1e12 ? ts * 1000 : ts) : Date.parse(String(ts));
  if (!Number.isFinite(ms)) return "";
  const d = new Date(ms);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

const MODEL_SOURCE_LABEL_KEYS: Record<AiModelCatalogResponse["source"], string> = {
  live: "ai.modelSource.live",
  config: "ai.modelSource.config",
  fallback: "ai.modelSource.fallback",
};

const IconModelChip: React.FC<{ size?: number }> = ({ size = 11.5 }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.65}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d="M12 3.5 4 7.8l8 4.3 8-4.3L12 3.5Z" />
    <path d="m4 12.2 8 4.3 8-4.3" />
    <path d="m4 16.6 8 4.3 8-4.3" />
  </svg>
);

function getConfiguredModelForDriver(cfg: AiConfigState, driver: AiDriverId): string {
  if (driver === "api") return (cfg.api.model || "").trim();
  if (driver === "antigravity") return (cfg.antigravity_model || "").trim();
  if (driver === "codex") return (cfg.codex_model || "").trim();
  return (cfg.acp_model || "").trim();
}

function shortenModelLabel(modelId: string): string {
  const trimmed = modelId.trim();
  if (!trimmed) return "";
  const parts = trimmed.split("/");
  return parts[parts.length - 1] || trimmed;
}

function normalizeToolStatus(status: string): string {
  const s = status.trim().toLowerCase();
  if (s === "in_progress" || s === "pending" || s === "started") return "running";
  if (s === "failed") return "error";
  return s || "completed";
}

function isToolRunning(status: string): boolean {
  const s = status.trim().toLowerCase();
  return s === "running" || s === "in_progress" || s === "pending" || s === "started";
}

function isToolOk(status: string): boolean {
  return status === "completed" || status === "success" || status === "ok";
}

function isToolError(status: string): boolean {
  return status === "error" || status === "denied" || status === "failed";
}

function formatElapsedTimer(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function cleanToolName(raw: string | null | undefined): string {
  let name = String(raw ?? "").trim();
  if (!name) return "call_mcp_tool";
  const lower = name.toLowerCase();
  if (lower === "call_mcp_tool" || lower === "mcp_tool" || lower === "mcp_call") {
    return lower === "mcp_call" ? "call_mcp_tool" : lower;
  }
  let prev = "";
  while (name !== prev) {
    prev = name;
    name = name
      .replace(
        /^(?:mcp\s+tool|mcp__utatan__|mcp__[a-z0-9_-]+__|mcp_utatan_|utatan__|utatan\.|utatan:|mcp:|tool\s*:)\s*:?\s*/i,
        ""
      )
      .trim();
  }
  return name || "call_mcp_tool";
}

function simplifyReadFileText(rawText: string): { text: string; isSchema: boolean; schemaTool: string } {
  const raw = rawText.trim();
  if (!raw) return { text: "", isSchema: false, schemaTool: "" };
  const stripped = raw.replace(/^Show\s+lines?\s+\d+-\d+\s+of\s+\d+\s+\d+:\s*/i, "").trim();
  const braceIdx = stripped.indexOf("{");
  const jsonCandidate = braceIdx >= 0 ? stripped.slice(braceIdx) : stripped;
  try {
    const parsed = JSON.parse(jsonCandidate) as Record<string, unknown>;
    if (parsed && typeof parsed === "object") {
      if (typeof parsed.tool_name === "string" && parsed.tool_name.trim()) {
        const tn = parsed.tool_name.trim();
        const sm = typeof parsed.summary === "string" ? parsed.summary.trim() : "";
        return { text: sm || translate("ai.tool.readResult", { name: tn }), isSchema: false, schemaTool: "" };
      }
      if (
        typeof parsed.name === "string" &&
        parsed.name.trim() &&
        ("description" in parsed || "parameters" in parsed || "inputSchema" in parsed)
      ) {
        const tn = parsed.name.trim();
        return { text: translate("ai.tool.readSchema", { name: tn }), isSchema: true, schemaTool: tn };
      }
    }
  } catch {
    const nameM = /"name"\s*:\s*"([a-zA-Z0-9_.:-]+)"/.exec(stripped);
    const descM = /"description"\s*:\s*"/.exec(stripped);
    if (nameM && descM) {
      return { text: translate("ai.tool.readSchema", { name: nameM[1] }), isSchema: true, schemaTool: nameM[1] };
    }
    const tnM = /"tool_name"\s*:\s*"([a-zA-Z0-9_.:-]+)"/.exec(stripped);
    const sumM = /"summary"\s*:\s*"([^"\\]{1,180})/.exec(stripped);
    if (sumM && tnM) {
      return { text: sumM[1].trim(), isSchema: false, schemaTool: "" };
    }
    if (tnM) {
      return { text: translate("ai.tool.readResult", { name: tnM[1] }), isSchema: false, schemaTool: "" };
    }
  }
  return { text: raw, isSchema: false, schemaTool: "" };
}

function extractSchemaToolFromSummary(sum: string, anchored: boolean): string | null {
  const trimmed = sum.trim();
  if (!trimmed) return null;
  const prefixes: string[] = [];
  for (const lng of SUPPORTED_UI_LANGUAGES) {
    const base = translate("ai.tool.readSchema", { name: "" }, lng)
      .replace(/[:\uFF1A\s]+$/, "")
      .trim();
    if (base && !prefixes.includes(base)) {
      prefixes.push(base);
    }
  }
  prefixes.push("Read tool definition");
  for (const prefix of prefixes) {
    const escaped = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp(
      `${anchored ? "^" : ""}${escaped}\\s*[:\\uFF1A]\\s*([a-zA-Z0-9_.:-]+)`,
      "i"
    );
    const m = re.exec(trimmed);
    if (m) return m[1];
  }
  return null;
}

function getSchemaReadToolName(t: ToolExecutionRecord): string | null {
  if (t.category === "internal_schema" && !isToolError(t.status)) {
    const sum = (t.summary || "").trim();
    const extracted = extractSchemaToolFromSummary(sum, false);
    return extracted || sum || t.tool_name;
  }
  const nm = cleanToolName(t.tool_name || t.title).toLowerCase();
  if (nm === "read_file" && !isToolError(t.status)) {
    const sum = (t.summary || "").trim();
    const sumMatch = extractSchemaToolFromSummary(sum, true);
    if (sumMatch) return sumMatch;
    const argsRaw = (t.args_preview || "").trim();
    if (argsRaw) {
      const pathMatch = /[/\\]mcp[/\\]utatan[/\\]([a-zA-Z0-9_.-]+)\.json/i.exec(argsRaw);
      if (pathMatch) return pathMatch[1];
    }
    const raw = (sum || t.result_preview || "").trim();
    if (raw) {
      const info = simplifyReadFileText(raw);
      if (info.isSchema) return info.schemaTool || info.text;
    }
  }
  return null;
}

interface GroupedToolEntry {
  key: string;
  record: ToolExecutionRecord;
  name: string;
  detail: string;
  isError: boolean;
  count: number;
}

function aggregateToolRows(
  items: ToolExecutionRecord[],
  fallbackErrorText: string
): GroupedToolEntry[] {
  const out: GroupedToolEntry[] = [];
  const errIndexBySig = new Map<string, number>();
  for (const t of items) {
    const disp = resolveToolDisplay(t, { fallbackErrorText });
    if (disp.isError) {
      const sig = `${disp.name}\0${disp.detail}`;
      const existingIdx = errIndexBySig.get(sig);
      if (existingIdx !== undefined) {
        out[existingIdx] = { ...out[existingIdx], count: out[existingIdx].count + 1 };
        continue;
      }
      errIndexBySig.set(sig, out.length);
    }
    out.push({
      key: t.id,
      record: t,
      name: disp.name,
      detail: disp.detail,
      isError: disp.isError,
      count: 1,
    });
  }
  return out;
}

function isRedundantWithToolName(
  candidate: string,
  cleanedName: string,
  rawName: string
): boolean {
  const c = candidate.trim();
  if (!c) return true;
  const cLow = c.toLowerCase();
  if (cLow === cleanedName.toLowerCase() || cLow === rawName.trim().toLowerCase()) {
    return true;
  }
  if (cleanToolName(c).toLowerCase() === cleanedName.toLowerCase()) {
    return true;
  }
  return false;
}

function resolveToolDisplay(
  t: ToolExecutionRecord,
  opts?: { fallbackErrorText?: string }
): { name: string; detail: string; isError: boolean } {
  const rawName = String(t.tool_name || t.title || "call_mcp_tool");
  const name = cleanToolName(rawName);
  const errState = isToolError(t.status);
  const candidates: Array<{ text: string | null | undefined; asErr: boolean }> = [
    { text: t.error, asErr: true },
    { text: t.summary, asErr: errState },
    { text: t.args_preview, asErr: false },
    { text: t.title, asErr: false },
  ];
  for (const item of candidates) {
    const rawTxt = typeof item.text === "string" ? item.text.trim() : "";
    if (!rawTxt) continue;
    const txt =
      name.toLowerCase() === "read_file" && !item.asErr && !errState
        ? simplifyReadFileText(rawTxt).text
        : rawTxt;
    if (txt && !isRedundantWithToolName(txt, name, rawName)) {
      const friendlyDetail =
        (item.asErr || errState) &&
        name === "call_mcp_tool" &&
        txt.includes("missing property 'ToolName'")
          ? translate("ai.tool.missingToolName")
          : txt;
      return { name, detail: friendlyDetail, isError: item.asErr || errState };
    }
  }
  if (errState) {
    return {
      name,
      detail: opts?.fallbackErrorText ?? translate("ai.tool.validationFailedRetrying"),
      isError: true,
    };
  }
  return { name, detail: "", isError: false };
}

/** Safe minimal Markdown renderer without dangerouslySetInnerHTML. */
function renderInlineNodes(text: string, keyPrefix: string): React.ReactNode[] {
  const nodes: React.ReactNode[] = [];
  const regex = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let idx = 0;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIdx) {
      nodes.push(text.slice(lastIdx, match.index));
    }
    const token = match[0];
    if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code key={`${keyPrefix}_c${idx++}`} className="ai-md-inline-code">
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(<strong key={`${keyPrefix}_b${idx++}`}>{token.slice(2, -2)}</strong>);
    }
    lastIdx = match.index + token.length;
  }
  if (lastIdx < text.length) {
    nodes.push(text.slice(lastIdx));
  }
  return nodes;
}

const CleanMarkdown: React.FC<{ text: string }> = React.memo(({ text }) => {
  const blocks = useMemo(() => {
    const parts: Array<
      | { kind: "code"; content: string }
      | { kind: "list"; items: string[] }
      | { kind: "p"; content: string }
    > = [];
    const fenceRe = /```[a-zA-Z0-9_-]*\r?\n([\s\S]*?)```/g;
    let last = 0;
    let m: RegExpExecArray | null;
    const pushProse = (chunk: string) => {
      const lines = chunk.split(/\r?\n/);
      let paraBuf: string[] = [];
      let listBuf: string[] = [];
      const flushPara = () => {
        if (paraBuf.length > 0) {
          parts.push({ kind: "p", content: paraBuf.join("\n") });
          paraBuf = [];
        }
      };
      const flushList = () => {
        if (listBuf.length > 0) {
          parts.push({ kind: "list", items: listBuf });
          listBuf = [];
        }
      };
      for (const rawLine of lines) {
        const trimmed = rawLine.trim();
        if (!trimmed) {
          flushPara();
          flushList();
          continue;
        }
        const listMatch = /^(?:[-*+]|\d+\.)\s+(.*)$/.exec(trimmed);
        if (listMatch) {
          flushPara();
          listBuf.push(listMatch[1]);
        } else {
          flushList();
          paraBuf.push(trimmed);
        }
      }
      flushPara();
      flushList();
    };

    while ((m = fenceRe.exec(text)) !== null) {
      if (m.index > last) pushProse(text.slice(last, m.index));
      parts.push({ kind: "code", content: m[1].replace(/\r?\n$/, "") });
      last = m.index + m[0].length;
    }
    if (last < text.length) pushProse(text.slice(last));
    return parts;
  }, [text]);

  return (
    <div className="ai-assistant-body">
      {blocks.map((blk, i) => {
        if (blk.kind === "code") {
          return (
            <pre key={i} className="ai-md-codeblock">
              <code>{blk.content}</code>
            </pre>
          );
        }
        if (blk.kind === "list") {
          return (
            <ul key={i} className="ai-md-ul">
              {blk.items.map((item, j) => (
                <li key={j}>{renderInlineNodes(item, `l${i}_${j}`)}</li>
              ))}
            </ul>
          );
        }
        return (
          <p key={i} className="ai-md-p">
            {renderInlineNodes(blk.content, `p${i}`)}
          </p>
        );
      })}
    </div>
  );
});

interface StepCardProps {
  tx: AiTransactionRecord;
  busyTxId: string | null;
  checkpointPromptTxId: string | null;
  showCheckpointAction?: boolean;
  onFocus: (tx: AiTransactionRecord) => void;
  onPlay: (tx: AiTransactionRecord) => void;
  onRevertSingle: (tx: AiTransactionRecord) => void;
  onRevertCheckpoint: (tx: AiTransactionRecord) => void;
  onRedo: (tx: AiTransactionRecord) => void;
}

const StepTransactionCard: React.FC<StepCardProps> = ({
  tx,
  busyTxId,
  checkpointPromptTxId,
  showCheckpointAction = false,
  onFocus,
  onPlay,
  onRevertSingle,
  onRevertCheckpoint,
  onRedo,
}) => {
  const { t } = useI18n();
  const [expanded, setExpanded] = useState(false);
  const rangeLabel = formatTickRangeLabel(tx.affected_range_ticks);
  const isBusy = busyTxId === tx.id;
  const needsCheckpointPrompt = checkpointPromptTxId === tx.id;
  const hasRange = Boolean(
    tx.affected_range_ticks && tx.affected_range_ticks[1] >= tx.affected_range_ticks[0]
  );
  const stepCount = tx.steps.length || 1;

  return (
    <div className={`ai-step-card ${tx.reverted ? "is-reverted" : ""}`}>
      <div className="ai-step-card-head">
        <div className="ai-step-card-info">
          <div className="ai-step-card-title-row">
            <span className="ai-step-card-title" title={tx.title || tx.summary}>
              {tx.title || tx.summary || t("ai.step.defaultTitle")}
            </span>
            {tx.reverted && (
              <span className="ai-step-reverted-tag">{t("ai.step.revertedTag")}</span>
            )}
          </div>
          <div className="ai-step-meta-row">
            <span className="ai-step-pill source">{SOURCE_LABELS[tx.source] ?? tx.source}</span>
            {tx.affected_track_ids.length > 0 && (
              <span className="ai-step-pill">
                {t(
                  tx.affected_track_ids.length === 1
                    ? "ai.step.trackOne"
                    : "ai.step.trackMany",
                  { count: tx.affected_track_ids.length }
                )}
              </span>
            )}
            {rangeLabel && <span className="ai-step-pill">{rangeLabel}</span>}
            <span className="ai-step-pill">
              {t(stepCount === 1 ? "ai.step.stepOne" : "ai.step.stepMany", {
                count: stepCount,
              })}
            </span>
            {tx.created_at && (
              <span className="ai-step-pill">{formatShortTime(tx.created_at)}</span>
            )}
          </div>
        </div>

        <div className="ai-step-actions">
          <button
            type="button"
            className="ai-icon-btn"
            aria-label={t("ai.step.focusAria")}
            data-tip={t("ai.step.focusTip")}
            disabled={!hasRange && tx.affected_track_ids.length === 0}
            onClick={() => onFocus(tx)}
          >
            <IconFocusTarget size={13} />
          </button>
          <button
            type="button"
            className="ai-icon-btn"
            aria-label={t("ai.step.auditionAria")}
            data-tip={t("ai.step.auditionTip")}
            disabled={!hasRange}
            onClick={() => onPlay(tx)}
          >
            <IconPlay size={12.5} />
          </button>
          {tx.reverted ? (
            <button
              type="button"
              className="ai-icon-btn"
              aria-label={t("ai.step.restoreAria")}
              data-tip={t("ai.step.restoreTip")}
              disabled={isBusy}
              onClick={() => onRedo(tx)}
            >
              <IconStepRestore size={13} />
            </button>
          ) : (
            <button
              type="button"
              className="ai-icon-btn"
              aria-label={t("ai.step.revertAria")}
              data-tip={t("ai.step.revertTip")}
              disabled={isBusy}
              onClick={() => onRevertSingle(tx)}
            >
              <IconStepRevert size={13} />
            </button>
          )}
          {showCheckpointAction && !tx.reverted && (
            <button
              type="button"
              className="ai-icon-btn"
              aria-label={t("ai.step.checkpointAria")}
              data-tip={t("ai.step.checkpointTip")}
              disabled={isBusy}
              onClick={() => onRevertCheckpoint(tx)}
            >
              <IconCheckpoint size={13} />
            </button>
          )}
          {tx.steps.length > 0 && (
            <button
              type="button"
              className={`ai-icon-btn ${expanded ? "active" : ""}`}
              aria-label={t("ai.step.detailsAria")}
              data-tip={
                expanded ? t("ai.step.collapseDetailsTip") : t("ai.step.expandDetailsTip")
              }
              onClick={() => setExpanded((v) => !v)}
            >
              <IconChevron size={12.5} collapsed={!expanded} />
            </button>
          )}
        </div>
      </div>

      {needsCheckpointPrompt && !tx.reverted && (
        <div className="ai-step-details">
          <div className="ai-step-detail-item">
            <div className="ai-step-detail-top is-checkpoint-prompt">
              <span style={{ color: "var(--amber)" }}>
                {t("ai.step.checkpointRequiredMsg")}
              </span>
              <button
                type="button"
                className="ai-mini-btn primary"
                disabled={isBusy}
                onClick={() => onRevertCheckpoint(tx)}
              >
                <IconCheckpoint size={12} />
                <span>{t("ai.step.checkpointBtn")}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {expanded && tx.steps.length > 0 && (
        <div className="ai-step-details">
          {tx.steps.map((st) => {
            const disp = resolveToolDisplay(st, {
              fallbackErrorText: t("ai.tool.validationFailed"),
            });
            return (
              <div key={st.id} className="ai-step-detail-item">
                <div className="ai-step-detail-top">
                  <span className="ai-tool-left">
                    {isToolRunning(st.status) ? (
                      <span className="ai-tool-spinner" />
                    ) : isToolError(st.status) ? (
                      <span className="ai-tool-icon-err">
                        <IconAlertCircle size={12} />
                      </span>
                    ) : (
                      <span className="ai-tool-icon-ok">
                        <IconCheck size={12} />
                      </span>
                    )}
                    <span className="ai-tool-name">{disp.name}</span>
                  </span>
                  {disp.detail && !st.error && (
                    <span className="ai-tool-summary" title={disp.detail}>
                      {disp.detail}
                    </span>
                  )}
                </div>
                {st.args_preview && st.args_preview.trim() !== disp.detail && (
                  <div className="ai-step-detail-args" title={st.args_preview}>
                    {st.args_preview}
                  </div>
                )}
                {st.error && (
                  <div className="ai-step-detail-args" style={{ color: "var(--danger)" }}>
                    {st.error}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

interface DrawerModelFieldProps {
  label: string;
  placeholder: string;
  value: string;
  onChange: (next: string) => void;
  catalog?: AiModelCatalogResponse;
  loading: boolean;
  allowDefaultOption?: boolean;
  onEnsureLoaded: () => void;
  onRefresh: () => void;
}

const DrawerModelField: React.FC<DrawerModelFieldProps> = ({
  label,
  placeholder,
  value,
  onChange,
  catalog,
  loading,
  allowDefaultOption = false,
  onEnsureLoaded,
  onRefresh,
}) => {
  const { t } = useI18n();
  const [listOpen, setListOpen] = useState(false);
  const models = catalog?.models ?? [];
  const trimmedVal = value.trim();

  const handleToggleList = () => {
    const next = !listOpen;
    setListOpen(next);
    if (next) {
      onEnsureLoaded();
    }
  };

  return (
    <div className="ai-field">
      <div className="ai-field-label">
        <span>{label}</span>
        {loading ? (
          <span className="ai-field-meta">{t("ai.models.fetching")}</span>
        ) : catalog ? (
          <span className="ai-field-meta">
            {models.length > 0
              ? t(
                  models.length === 1
                    ? "ai.models.countOneWithSource"
                    : "ai.models.countWithSource",
                  {
                    count: models.length,
                    source: t(MODEL_SOURCE_LABEL_KEYS[catalog.source]),
                  }
                )
              : catalog.default_model
                ? t("ai.models.defaultShort", {
                    model: shortenModelLabel(catalog.default_model),
                  })
                : t(MODEL_SOURCE_LABEL_KEYS[catalog.source])}
          </span>
        ) : null}
      </div>

      <div className="ai-input-row">
        <input
          type="text"
          className="ai-input"
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
        <button
          type="button"
          className={`ai-icon-btn ${listOpen ? "active" : ""}`}
          aria-label={t("ai.models.toggleListAria")}
          data-tip={listOpen ? t("ai.models.collapseListTip") : t("ai.models.expandListTip")}
          onClick={handleToggleList}
        >
          <IconChevron size={12.5} collapsed={!listOpen} />
        </button>
        <button
          type="button"
          className="ai-icon-btn"
          aria-label={t("ai.models.fetchAria")}
          data-tip={t("ai.models.fetchTip")}
          disabled={loading}
          onClick={() => {
            setListOpen(true);
            onRefresh();
          }}
        >
          <IconRefresh size={12.5} className={loading ? "ai-spin-svg" : undefined} />
        </button>
      </div>

      {listOpen && (
        <div className="ai-drawer-model-panel">
          {catalog?.error && (
            <div className="ai-model-pop-notice">
              <IconAlertCircle size={11.5} />
              <span>{catalog.error}</span>
            </div>
          )}

          {loading && models.length === 0 ? (
            <div className="ai-model-pop-empty">
              <span className="ai-tool-spinner" />
              <span>{t("ai.models.fetchingList")}</span>
            </div>
          ) : (
            <div className="ai-drawer-model-list">
              {allowDefaultOption && (
                <button
                  type="button"
                  className={`ai-model-item ${!trimmedVal ? "active" : ""}`}
                  onClick={() => {
                    onChange("");
                    setListOpen(false);
                  }}
                >
                  <div className="ai-model-item-main">
                    <span className="ai-model-item-name">{t("ai.models.useDefault")}</span>
                    {catalog?.default_model && (
                      <span className="ai-model-item-sub">{catalog.default_model}</span>
                    )}
                  </div>
                  <span className="ai-model-item-right">
                    <span className="ai-model-tag">{t("ai.models.autoTag")}</span>
                    {!trimmedVal && (
                      <span className="ai-model-check">
                        <IconCheck size={11.5} />
                      </span>
                    )}
                  </span>
                </button>
              )}

              {models.map((m) => {
                const isSelected = trimmedVal === m.id;
                const showSubId = m.name !== m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={`ai-model-item ${isSelected ? "active" : ""}`}
                    title={m.description ? `${m.id} — ${m.description}` : m.id}
                    onClick={() => {
                      onChange(m.id);
                      setListOpen(false);
                    }}
                  >
                    <div className="ai-model-item-main">
                      <span className="ai-model-item-name">{m.name}</span>
                      {(showSubId || m.description) && (
                        <span className="ai-model-item-sub">
                          {showSubId ? m.id : m.description}
                        </span>
                      )}
                    </div>
                    <span className="ai-model-item-right">
                      {m.is_default && (
                        <span className="ai-model-tag">{t("ai.models.defaultTag")}</span>
                      )}
                      {isSelected && (
                        <span className="ai-model-check">
                          <IconCheck size={11.5} />
                        </span>
                      )}
                    </span>
                  </button>
                );
              })}

              {models.length === 0 && (
                <div className="ai-model-pop-empty">
                  <span>{t("ai.models.emptyDrawer")}</span>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export const StandaloneAiApp: React.FC<StandaloneAiAppProps> = ({
  embedded = false,
  floatingPrefs = null,
  onFloatingPrefsChange,
  onCloseEmbedded,
  onRequestSaveFromEmbedded,
  onRunningStateChange,
  externalContextHint = null,
}) => {
  const { lang, t } = useI18n();
  const senderIdRef = useRef<string>(
    `ai_win_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
  );
  const channelRef = useRef<BroadcastChannel | null>(null);
  const lastPrefsJsonRef = useRef<string>("");

  // Window chrome state (standalone native OS window vs embedded browser overlay)
  const [themeState, setThemeState] = useState<AiThemeState>(INITIAL_THEME);
  const [contextHint, setContextHint] = useState<AiWorkspaceContextHint | null>(
    externalContextHint
  );
  const [onTop, setOnTop] = useState<boolean>(floatingPrefs?.onTop ?? true);
  const [translucent, setTranslucent] = useState<boolean>(floatingPrefs?.translucent ?? false);
  const [collapsed, setCollapsed] = useState<boolean>(floatingPrefs?.collapsed ?? false);
  const [isHovered, setIsHovered] = useState<boolean>(false);
  const [isFocused, setIsFocused] = useState<boolean>(true);
  const [nativeShell, setNativeShell] = useState<boolean>(() => !embedded && isStandaloneAiShell());
  const [nativeDrag, setNativeDrag] = useState<boolean>(() => !embedded && hasNativeWindowDrag());

  // Embedded overlay geometry state
  const [embedRect, setEmbedRect] = useState<AiWindowPrefs>(() =>
    loadInitialEmbedPrefs(floatingPrefs)
  );
  const embedRectRef = useRef<AiWindowPrefs>(embedRect);
  embedRectRef.current = embedRect;
  const [embedInteracting, setEmbedInteracting] = useState<boolean>(false);
  const embedCleanupRef = useRef<(() => void) | null>(null);

  const expandedHeightRef = useRef<number>(
    floatingPrefs?.height && floatingPrefs.height >= 260
      ? Math.round(floatingPrefs.height)
      : DEFAULT_EXPANDED_HEIGHT
  );
  const dragSyncPendingRef = useRef<boolean>(false);
  const lastTopbarDownRef = useRef<{
    time: number;
    clientX: number;
    clientY: number;
    screenX: number;
    screenY: number;
  } | null>(null);

  const onTopRef = useRef<boolean>(onTop);
  onTopRef.current = onTop;
  const translucentRef = useRef<boolean>(translucent);
  translucentRef.current = translucent;
  const collapsedRef = useRef<boolean>(collapsed);
  collapsedRef.current = collapsed;

  // AI backend & conversation state
  const [status, setStatus] = useState<AiStatusResponse | null>(null);
  const [config, setConfig] = useState<AiConfigState>(INITIAL_CONFIG);
  const [snippets, setSnippets] = useState<AiMcpSnippetsResponse | null>(null);
  const [sessions, setSessions] = useState<AiSessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");
  const activeSessionIdRef = useRef<string>(activeSessionId);
  activeSessionIdRef.current = activeSessionId;
  const [messages, setMessages] = useState<AiChatMessage[]>([]);
  const [approvals, setApprovals] = useState<PendingApproval[]>([]);
  const [transactions, setTransactions] = useState<AiTransactionRecord[]>([]);
  const [sseConnected, setSseConnected] = useState<boolean>(false);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [liveStatus, setLiveStatus] = useState<LiveStatusState>({
    kind: "key",
    key: "ai.status.ready",
  });
  const liveStatusLine = useMemo(() => {
    if (liveStatus.kind === "key") {
      return t(liveStatus.key, liveStatus.params);
    }
    if (liveStatus.kind === "driver") {
      return t("ai.status.switchedDriver", {
        driver: t(DRIVER_META[liveStatus.driver].labelKey),
      });
    }
    return liveStatus.text;
  }, [liveStatus, t]);
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const runStartRef = useRef<number | null>(null);
  const [externalMcpPulse, setExternalMcpPulse] = useState<boolean>(false);
  const [expandedSchemas, setExpandedSchemas] = useState<Record<string, boolean>>({});

  // Composer & UI state
  const [draft, setDraft] = useState<string>("");
  const [attachContext, setAttachContext] = useState<boolean>(true);
  const [driverMenuOpen, setDriverMenuOpen] = useState<boolean>(false);
  const [modelMenuOpen, setModelMenuOpen] = useState<boolean>(false);
  const [customModelInput, setCustomModelInput] = useState<string>("");
  const [modelCatalogs, setModelCatalogs] = useState<
    Partial<Record<AiDriverId, AiModelCatalogResponse>>
  >({});
  const [modelLoadingMap, setModelLoadingMap] = useState<
    Partial<Record<AiDriverId, boolean>>
  >({});
  const [modelSwitching, setModelSwitching] = useState<boolean>(false);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("driver");
  const [snippetTab, setSnippetTab] = useState<SnippetTab>("antigravity");
  const [expandedThinking, setExpandedThinking] = useState<Record<string, boolean>>({});
  const [expandedRetries, setExpandedRetries] = useState<Record<string, boolean>>({});
  const [busyTxId, setBusyTxId] = useState<string | null>(null);
  const [checkpointPromptTxId, setCheckpointPromptTxId] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [selectionCopyMenu, setSelectionCopyMenu] = useState<{
    x: number;
    y: number;
    text: string;
  } | null>(null);
  const copiedTimerRef = useRef<number | null>(null);
  const shellRef = useRef<HTMLDivElement | null>(null);

  // Config form local drafts
  const [cfgDriver, setCfgDriver] = useState<AiDriverId>("api");
  const [cfgProtocol, setCfgProtocol] = useState<AiApiProtocol>("openai_compat");
  const [cfgBaseUrl, setCfgBaseUrl] = useState<string>("https://api.openai.com/v1");
  const [cfgModel, setCfgModel] = useState<string>("gpt-4o-mini");
  const [cfgApiKeyInput, setCfgApiKeyInput] = useState<string>("");
  const [cfgShowApiKey, setCfgShowApiKey] = useState<boolean>(false);
  const [cfgAntigravityPath, setCfgAntigravityPath] = useState<string>("");
  const [cfgAntigravityModel, setCfgAntigravityModel] = useState<string>("");
  const [cfgCodexPath, setCfgCodexPath] = useState<string>("");
  const [cfgCodexModel, setCfgCodexModel] = useState<string>("");
  const [cfgAcpCommand, setCfgAcpCommand] = useState<string>("");
  const [cfgAcpArgs, setCfgAcpArgs] = useState<string>("");
  const [cfgAcpModel, setCfgAcpModel] = useState<string>("");
  const [cfgSaving, setCfgSaving] = useState<boolean>(false);
  const [cfgFeedback, setCfgFeedback] = useState<{
    ok: boolean;
    key?: string;
    text?: string;
  } | null>(null);

  const configRef = useRef<AiConfigState>(config);
  configRef.current = config;
  const driverMenuRef = useRef<HTMLDivElement | null>(null);
  const modelMenuRef = useRef<HTMLDivElement | null>(null);
  const inflightModelFetchRef = useRef<Partial<Record<AiDriverId, Promise<void>>>>({});
  const streamRef = useRef<HTMLDivElement | null>(null);
  const pinnedToBottomRef = useRef<boolean>(true);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const mcpPulseTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (externalContextHint) {
      setContextHint(externalContextHint);
    }
  }, [externalContextHint]);

  const onRunningStateChangeRef = useRef(onRunningStateChange);
  onRunningStateChangeRef.current = onRunningStateChange;

  // Live elapsed timer & BroadcastChannel / parent sync while AI is actively working
  useEffect(() => {
    onRunningStateChangeRef.current?.(isRunning, liveStatusLine);
    if (!embedded) {
      channelRef.current?.postMessage({
        type: "activity_state",
        senderId: senderIdRef.current,
        running: isRunning,
        statusLine: liveStatusLine,
      } satisfies AiWindowSyncMessage);
    }
  }, [embedded, isRunning, liveStatusLine]);

  useEffect(() => {
    return () => {
      onRunningStateChangeRef.current?.(false, "");
      if (!embedded) {
        channelRef.current?.postMessage({
          type: "activity_state",
          senderId: senderIdRef.current,
          running: false,
          statusLine: "",
        } satisfies AiWindowSyncMessage);
      }
    };
  }, [embedded]);

  useEffect(() => {
    if (!isRunning) {
      runStartRef.current = null;
      setElapsedSec(0);
      return;
    }
    if (runStartRef.current === null) {
      runStartRef.current = Date.now();
    }
    const tick = () => {
      if (runStartRef.current === null) return;
      setElapsedSec(Math.floor((Date.now() - runStartRef.current) / 1000));
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [isRunning]);

  // Apply theme to document ONLY when running as standalone native subwindow
  useEffect(() => {
    if (embedded) return;
    applyAiThemeToDocument(themeState);
  }, [embedded, themeState]);

  // Keep standalone AI window title in sync with active UI language
  useEffect(() => {
    if (embedded) return;
    document.title = t("windows.aiTitle");
  }, [embedded, lang, t]);

  // Detect pywebview ready in standalone mode
  useEffect(() => {
    if (embedded) return;
    const refreshShell = () => {
      setNativeShell(isStandaloneAiShell());
      setNativeDrag(hasNativeWindowDrag());
    };
    refreshShell();
    window.addEventListener("pywebviewready", refreshShell);
    return () => window.removeEventListener("pywebviewready", refreshShell);
  }, [embedded]);

  // Native WinForms opacity when translucent mode is active (standalone window)
  useEffect(() => {
    if (embedded) return;
    const api = window.pywebview?.api;
    if (!api?.set_opacity) return;
    if (!translucent) {
      void api.set_opacity(1.0);
      return;
    }
    const target = isHovered
      ? OPACITY_TRANSLUCENT_HOVER
      : isFocused
        ? OPACITY_TRANSLUCENT_FOCUSED
        : OPACITY_TRANSLUCENT_IDLE;
    void api.set_opacity(target);
  }, [embedded, translucent, isHovered, isFocused, nativeShell]);

  // Close driver dropdown on outside click
  useEffect(() => {
    if (!driverMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (driverMenuRef.current && !driverMenuRef.current.contains(e.target as Node)) {
        setDriverMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [driverMenuOpen]);

  // Close quick model switcher popover on outside click or Escape
  useEffect(() => {
    if (!modelMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setModelMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setModelMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [modelMenuOpen]);

  // Sync config form state when backend config loads
  const applyLoadedConfig = useCallback((cfg: AiConfigState) => {
    setConfig(cfg);
    setCfgDriver(cfg.active_driver);
    setCfgProtocol(cfg.api.protocol);
    setCfgBaseUrl(cfg.api.base_url || "");
    setCfgModel(cfg.api.model || "");
    setCfgAntigravityPath(cfg.antigravity_path || "");
    setCfgAntigravityModel(cfg.antigravity_model || "");
    setCfgCodexPath(cfg.codex_path || "");
    setCfgCodexModel(cfg.codex_model || "");
    setCfgAcpCommand(cfg.acp.command || "");
    setCfgAcpArgs((cfg.acp.args || []).join(" "));
    setCfgAcpModel(cfg.acp_model || "");
  }, []);

  const fetchModelsForDriver = useCallback(
    async (driver: AiDriverId, refresh = false) => {
      if (!refresh && inflightModelFetchRef.current[driver]) {
        return inflightModelFetchRef.current[driver];
      }
      const task = (async () => {
        setModelLoadingMap((prev) => ({ ...prev, [driver]: true }));
        try {
          const catalog = await getAiModelsApi(driver, refresh);
          setModelCatalogs((prev) => ({ ...prev, [driver]: catalog }));
        } catch (err) {
          const errMsg = err instanceof Error ? err.message : translate("ai.models.fetchFailed");
          setModelCatalogs((prev) => {
            const existing = prev[driver];
            return {
              ...prev,
              [driver]: existing
                ? { ...existing, error: errMsg }
                : {
                    driver,
                    current_model: getConfiguredModelForDriver(configRef.current, driver),
                    default_model: "",
                    models: [],
                    source: "fallback",
                    error: errMsg,
                  },
            };
          });
        } finally {
          setModelLoadingMap((prev) => ({ ...prev, [driver]: false }));
          delete inflightModelFetchRef.current[driver];
        }
      })();
      inflightModelFetchRef.current[driver] = task;
      return task;
    },
    []
  );

  // Auto-load models when model popover opens or active driver changes while open
  useEffect(() => {
    if (!modelMenuOpen) return;
    if (!modelCatalogs[config.active_driver]) {
      void fetchModelsForDriver(config.active_driver, false);
    }
  }, [modelMenuOpen, config.active_driver, modelCatalogs, fetchModelsForDriver]);

  // Auto-load models for selected driver when driver configuration tab is open
  useEffect(() => {
    if (!drawerOpen || drawerTab !== "driver") return;
    if (!modelCatalogs[cfgDriver]) {
      void fetchModelsForDriver(cfgDriver, false);
    }
  }, [drawerOpen, drawerTab, cfgDriver, modelCatalogs, fetchModelsForDriver]);

  const refreshBackendSnapshot = useCallback(async (forceRefreshHarnesses = false) => {
    const [stRes, cfgRes, txRes] = await Promise.allSettled([
      getAiStatusApi(forceRefreshHarnesses),
      getAiConfigApi(),
      listAiTransactionsApi(),
    ]);
    if (stRes.status === "fulfilled") {
      const st = stRes.value;
      setStatus(st);
      if (st.theme && !embedded) {
        setThemeState(st.theme);
        syncUiLanguageFromTheme(st.theme);
      }
    }
    if (cfgRes.status === "fulfilled") {
      applyLoadedConfig(cfgRes.value);
    }
    if (txRes.status === "fulfilled") {
      setTransactions(txRes.value);
    }
  }, [applyLoadedConfig, embedded]);

  const hydrateSession = useCallback(async (sessionId: string) => {
    try {
      const detail: AiSessionDetail = await getAiSessionApi(sessionId);
      setActiveSessionId(detail.id);
      setMessages(detail.messages);
      setApprovals(detail.pending_approvals.filter((a) => !a.resolved));
      setIsRunning(Boolean(detail.running));
    } catch {
      // Ignore transient hydration failures
    }
  }, []);

  // Boot: load status, config, transactions, and sessions
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      await refreshBackendSnapshot();
      if (cancelled) return;
      try {
        const list = await listAiSessionsApi();
        if (cancelled) return;
        setSessions(list);
        if (list.length > 0) {
          await hydrateSession(list[0].id);
        } else {
          const created = await createAiSessionApi({ title: translate("ai.session.newTitle") });
          if (cancelled) return;
          setSessions([
            {
              id: created.id,
              title: created.title,
              driver: created.driver,
              created_at: created.created_at,
              updated_at: created.updated_at,
              message_count: created.messages.length,
              running: created.running,
            },
          ]);
          setActiveSessionId(created.id);
          setMessages(created.messages);
          setApprovals(created.pending_approvals.filter((a) => !a.resolved));
        }
      } catch {
        // Backend AI router unavailable or still booting
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshBackendSnapshot, hydrateSession]);

  // Fetch MCP snippets when MCP drawer tab is opened
  useEffect(() => {
    if (!drawerOpen || drawerTab !== "mcp") return;
    void getAiMcpSnippetApi()
      .then((sn) => setSnippets(sn))
      .catch(() => {});
  }, [drawerOpen, drawerTab]);

  // Emit native window bounds & preferences back to main window
  const emitPrefsToMain = useCallback(
    async (override?: Partial<AiWindowPrefs>) => {
      if (embedded) {
        const next: AiWindowPrefs = {
          ...embedRectRef.current,
          ...override,
          collapsed: override?.collapsed ?? collapsedRef.current,
          translucent: override?.translucent ?? translucentRef.current,
          onTop: override?.onTop ?? onTopRef.current,
        };
        embedRectRef.current = next;
        setEmbedRect(next);
        try {
          window.localStorage.setItem(EMBED_STORAGE_KEY, JSON.stringify(next));
        } catch {
          // Ignore quota
        }
        onFloatingPrefsChange?.(next);
        return;
      }

      let x = override?.x ?? 120;
      let y = override?.y ?? 120;
      let width = override?.width ?? Math.max(320, window.innerWidth || 410);
      let height = override?.height ?? expandedHeightRef.current;

      const getBounds = window.pywebview?.api?.get_bounds;
      if (typeof getBounds === "function") {
        try {
          const b = await getBounds();
          if (b) {
            x = b.x;
            y = b.y;
            width = b.width;
            if (b.height >= 260) {
              expandedHeightRef.current = b.height;
              height = b.height;
            }
          }
        } catch {
          // Use cached bounds
        }
      } else if (!collapsedRef.current && window.innerHeight >= 260) {
        expandedHeightRef.current = window.innerHeight;
        height = window.innerHeight;
      }

      const nextPrefs: AiWindowPrefs = {
        x: Math.round(override?.x ?? x),
        y: Math.round(override?.y ?? y),
        width: Math.round(override?.width ?? width),
        height: Math.round(override?.height ?? height),
        collapsed: override?.collapsed ?? collapsedRef.current,
        translucent: override?.translucent ?? translucentRef.current,
        onTop: override?.onTop ?? onTopRef.current,
      };
      const json = JSON.stringify(nextPrefs);
      if (json === lastPrefsJsonRef.current) return;
      lastPrefsJsonRef.current = json;

      channelRef.current?.postMessage({
        type: "prefs_update",
        senderId: senderIdRef.current,
        prefs: nextPrefs,
      } satisfies AiWindowSyncMessage);
    },
    [embedded, onFloatingPrefsChange]
  );

  // Open BroadcastChannel for instant dark/light theme & context sync with main window
  useEffect(() => {
    const ch = openAiSyncChannel();
    channelRef.current = ch;
    if (ch) {
      ch.onmessage = (ev: MessageEvent<AiWindowSyncMessage>) => {
        const msg = ev.data;
        if (!msg || msg.senderId === senderIdRef.current) return;
        if (msg.type === "theme_push") {
          if (!embedded && msg.theme) {
            setThemeState(msg.theme);
            syncUiLanguageFromTheme(msg.theme);
          }
          if (msg.context) {
            setContextHint(msg.context);
          }
        }
      };
      if (!embedded) {
        ch.postMessage({
          type: "request_theme",
          senderId: senderIdRef.current,
        } satisfies AiWindowSyncMessage);
      }
    }
    return () => {
      if (ch) ch.close();
      channelRef.current = null;
    };
  }, [embedded]);

  // Focus/blur/resize & periodic status polling fallback in standalone mode
  useEffect(() => {
    if (embedded) {
      const onWinResize = () => {
        const { vw, vh } = getViewportSize();
        setEmbedRect((prev) => clampEmbedGeometry(prev, vw, vh));
      };
      window.addEventListener("resize", onWinResize);
      return () => {
        embedCleanupRef.current?.();
        window.removeEventListener("resize", onWinResize);
      };
    }

    const flushDragBounds = () => {
      if (!dragSyncPendingRef.current) return;
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onFocus = () => {
      setIsFocused(true);
      flushDragBounds();
      channelRef.current?.postMessage({
        type: "request_theme",
        senderId: senderIdRef.current,
      } satisfies AiWindowSyncMessage);
    };
    const onBlur = () => {
      setIsFocused(false);
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onResize = () => {
      if (!collapsedRef.current && window.innerHeight >= 260) {
        expandedHeightRef.current = window.innerHeight;
      }
      void emitPrefsToMain();
    };
    const onMouseUp = () => {
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };
    const onMouseMove = (e: MouseEvent) => {
      if (dragSyncPendingRef.current && (e.buttons & 1) === 0) {
        flushDragBounds();
      }
    };
    const onPageHide = () => {
      dragSyncPendingRef.current = false;
      void emitPrefsToMain();
    };

    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);
    window.addEventListener("resize", onResize);
    window.addEventListener("mouseup", onMouseUp);
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("pagehide", onPageHide);

    const statusPoll = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void emitPrefsToMain();
        void getAiStatusApi()
          .then((st) => {
            setStatus(st);
            if (st.theme) {
              setThemeState(st.theme);
              syncUiLanguageFromTheme(st.theme);
            }
          })
          .catch(() => {});
      }
    }, 3500);

    return () => {
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("mouseup", onMouseUp);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("pagehide", onPageHide);
      window.clearInterval(statusPoll);
    };
  }, [embedded, emitPrefsToMain]);

  // Handle incoming SSE real-time events
  const handleSseEvent = useCallback((ev: AiEventEnvelope) => {
    const p = ev.payload ?? {};
    const curSid = activeSessionIdRef.current;
    const isForActiveSession = !ev.session_id || !curSid || ev.session_id === curSid;

    const ensureAssistantMessage = (
      prev: AiChatMessage[],
      turnId: string | null
    ): AiChatMessage[] => {
      const targetIdx = turnId
        ? prev.findIndex((m) => m.role === "assistant" && m.turn_id === turnId)
        : prev.length > 0 && prev[prev.length - 1].role === "assistant"
          ? prev.length - 1
          : -1;
      if (targetIdx >= 0) return prev;
      return [
        ...prev,
        {
          id: `msg_${turnId || Date.now().toString(36)}`,
          role: "assistant",
          content: "",
          thinking: "",
          turn_id: turnId,
          created_at: Date.now(),
          status: "streaming",
          tools: [],
          transaction_ids: [],
        },
      ];
    };

    const updateTurnAssistant = (
      updater: (msg: AiChatMessage) => AiChatMessage
    ) => {
      setMessages((prev) => {
        const list = ensureAssistantMessage(prev, ev.turn_id);
        const idx = ev.turn_id
          ? list.findIndex((m) => m.role === "assistant" && m.turn_id === ev.turn_id)
          : list.length - 1;
        if (idx < 0) return list;
        return list.map((m, i) => (i === idx ? updater(m) : m));
      });
    };

    switch (ev.type) {
      case "turn_start": {
        if (!isForActiveSession) return;
        setIsRunning(true);
        setErrorBanner(null);
        setLiveStatus({ kind: "key", key: "ai.status.analyzing" });
        updateTurnAssistant((m) => ({ ...m, status: "streaming" }));
        break;
      }
      case "thinking_delta":
      case "agent_thought_chunk":
      case "thinking": {
        if (!isForActiveSession) return;
        const delta = String(p.delta ?? p.text ?? p.content ?? "");
        if (!delta) return;
        setLiveStatus({ kind: "key", key: "ai.status.thinking" });
        updateTurnAssistant((m) => ({
          ...m,
          thinking: (m.thinking || "") + delta,
          status: "streaming",
        }));
        break;
      }
      case "text_delta":
      case "message_delta":
      case "agent_message_chunk":
      case "delta": {
        if (!isForActiveSession) return;
        const delta = String(p.delta ?? p.text ?? p.content ?? "");
        if (!delta) return;
        setLiveStatus({ kind: "key", key: "ai.status.replying" });
        updateTurnAssistant((m) => ({
          ...m,
          content: m.content + delta,
          status: "streaming",
        }));
        break;
      }
      case "tool_start":
      case "tool_call":
      case "tool_update":
      case "tool_end":
      case "tool_result":
      case "tool_call_finished": {
        const rec = (p.record ?? p.tool ?? p) as Partial<ToolExecutionRecord>;
        const toolId = String(rec.id ?? p.tool_call_id ?? p.call_id ?? `t_${Date.now()}`);
        const rawToolName = String(rec.tool_name ?? p.name ?? rec.title ?? "tool");
        const cleanedName = cleanToolName(rawToolName);
        const statusVal = normalizeToolStatus(
          String(
            rec.status ??
              (ev.type === "tool_start" || ev.type === "tool_call" ? "running" : "completed")
          )
        );
        const built: ToolExecutionRecord = {
          id: toolId,
          tool_name: cleanedName,
          title: String(rec.title ?? cleanedName),
          summary: String(rec.summary ?? ""),
          category: String(rec.category ?? "project"),
          status: statusVal,
          args_preview: String(rec.args_preview ?? ""),
          result_preview: String(rec.result_preview ?? ""),
          affected_track_ids: Array.isArray(rec.affected_track_ids) ? rec.affected_track_ids : [],
          affected_range_ticks: Array.isArray(rec.affected_range_ticks)
            ? (rec.affected_range_ticks as [number, number])
            : null,
          started_at: rec.started_at ?? Date.now(),
          finished_at: rec.finished_at ?? null,
          error: typeof rec.error === "string" && rec.error.trim() ? rec.error.trim() : null,
        };
        if (isToolRunning(built.status)) {
          setLiveStatus({
            kind: "key",
            key: "ai.status.runningTool",
            params: { tool: cleanedName },
          });
        }
        if (isForActiveSession) {
          updateTurnAssistant((m) => {
            const existing = m.tools ?? [];
            const hit = existing.findIndex((t) => t.id === built.id);
            const nextTools =
              hit >= 0
                ? existing.map((t, i) => {
                    if (i !== hit) return t;
                    return {
                      ...t,
                      ...built,
                      tool_name:
                        built.tool_name && built.tool_name !== "tool"
                          ? built.tool_name
                          : cleanToolName(t.tool_name),
                      title: built.title && built.title !== "tool" ? built.title : t.title,
                      summary: built.summary || t.summary,
                      args_preview: built.args_preview || t.args_preview,
                      result_preview: built.result_preview || t.result_preview,
                      error: isToolOk(built.status)
                        ? null
                        : built.error || (isToolError(built.status) ? t.error : null),
                      affected_track_ids:
                        built.affected_track_ids.length > 0
                          ? built.affected_track_ids
                          : t.affected_track_ids,
                      affected_range_ticks:
                        built.affected_range_ticks ?? t.affected_range_ticks,
                    };
                  })
                : [...existing, built];
            return { ...m, tools: nextTools };
          });
        }
        break;
      }
      case "transaction_committed":
      case "transaction_updated":
      case "transaction":
      case "external_mcp_transaction": {
        const tx = (p.transaction ?? p) as AiTransactionRecord;
        if (!tx || !tx.id) return;
        setTransactions((prev) => {
          const hit = prev.findIndex((item) => item.id === tx.id);
          if (hit >= 0) {
            return prev.map((item, i) => (i === hit ? tx : item));
          }
          return [...prev, tx];
        });
        setLiveStatus(
          tx.title
            ? { kind: "raw", text: tx.title }
            : { kind: "key", key: "ai.status.stepApplied" }
        );
        if (tx.source === "external_mcp" || ev.type === "external_mcp_transaction") {
          setExternalMcpPulse(true);
          if (mcpPulseTimerRef.current !== null) window.clearTimeout(mcpPulseTimerRef.current);
          mcpPulseTimerRef.current = window.setTimeout(() => setExternalMcpPulse(false), 2600);
        } else if (isForActiveSession) {
          updateTurnAssistant((m) => {
            const ids = m.transaction_ids ?? [];
            return ids.includes(tx.id) ? m : { ...m, transaction_ids: [...ids, tx.id] };
          });
        }
        break;
      }
      case "transaction_reverted":
      case "transaction_restored":
      case "transaction_redone": {
        const isRevert = ev.type === "transaction_reverted";
        const txObj = p.transaction as AiTransactionRecord | undefined;
        const fallbackId = typeof p.tx_id === "string" ? p.tx_id : txObj?.id ?? "";
        const revertedIds = Array.isArray(p.reverted_tx_ids)
          ? (p.reverted_tx_ids as string[])
          : isRevert && fallbackId
            ? [fallbackId]
            : [];
        const restoredIds = Array.isArray(p.restored_tx_ids)
          ? (p.restored_tx_ids as string[])
          : !isRevert && fallbackId
            ? [fallbackId]
            : [];
        if (Array.isArray(p.transactions)) {
          setTransactions(p.transactions as AiTransactionRecord[]);
        } else {
          setTransactions((prev) =>
            prev.map((tx) => {
              if (revertedIds.includes(tx.id)) return { ...tx, reverted: true };
              if (restoredIds.includes(tx.id)) return { ...tx, reverted: false };
              return tx;
            })
          );
        }
        break;
      }
      case "approval_required":
      case "approval_requested": {
        const apr = (p.approval ?? p) as PendingApproval;
        if (!apr || !apr.id) return;
        setLiveStatus({ kind: "key", key: "ai.status.waitingApproval" });
        setApprovals((prev) => (prev.some((a) => a.id === apr.id) ? prev : [...prev, apr]));
        break;
      }
      case "approval_resolved": {
        const aid = String(p.approval_id ?? (p.approval as PendingApproval | undefined)?.id ?? "");
        if (aid) {
          setApprovals((prev) => prev.filter((a) => a.id !== aid));
        }
        break;
      }
      case "turn_end":
      case "turn_complete":
      case "turn_completed":
      case "turn_cancelled": {
        if (!isForActiveSession) return;
        const finalText = typeof p.text === "string" ? p.text : typeof p.content === "string" ? p.content : null;
        const isCancelled = ev.type === "turn_cancelled" || Boolean(p.cancelled);
        const errMsg = typeof p.error === "string" && p.error ? p.error : null;
        setIsRunning(false);
        setLiveStatus({
          kind: "key",
          key: errMsg ? "ai.status.error" : isCancelled ? "ai.status.cancelled" : "ai.status.ready",
        });
        updateTurnAssistant((m) => ({
          ...m,
          content: finalText && !m.content ? finalText : m.content,
          status: errMsg ? "error" : isCancelled ? "cancelled" : "done",
          error: errMsg ?? m.error,
        }));
        void listAiTransactionsApi()
          .then((list) => setTransactions(list))
          .catch(() => {});
        void listAiSessionsApi()
          .then((list) => setSessions(list))
          .catch(() => {});
        break;
      }
      case "error":
      case "turn_error": {
        if (!isForActiveSession) return;
        const errMsg = String(p.error ?? p.message ?? translate("ai.error.execution"));
        setIsRunning(false);
        setLiveStatus({ kind: "key", key: "ai.status.error" });
        updateTurnAssistant((m) => ({ ...m, status: "error", error: errMsg }));
        break;
      }
      case "workspace_status":
      case "status_update": {
        void getAiStatusApi()
          .then((st) => {
            setStatus(st);
            if (st.theme && !embedded) {
              setThemeState(st.theme);
              syncUiLanguageFromTheme(st.theme);
            }
          })
          .catch(() => {});
        break;
      }
      case "external_mcp_activity": {
        setExternalMcpPulse(true);
        if (mcpPulseTimerRef.current !== null) window.clearTimeout(mcpPulseTimerRef.current);
        mcpPulseTimerRef.current = window.setTimeout(() => setExternalMcpPulse(false), 2600);
        const extTx = p.transaction as AiTransactionRecord | undefined;
        if (extTx && extTx.id) {
          setTransactions((prev) => {
            const hit = prev.findIndex((item) => item.id === extTx.id);
            if (hit >= 0) return prev.map((item, i) => (i === hit ? extTx : item));
            return [...prev, extTx];
          });
        }
        if (typeof p.summary === "string" && p.summary) {
          setLiveStatus({ kind: "raw", text: `MCP: ${p.summary}` });
        }
        break;
      }
      default:
        break;
    }
  }, [embedded]);

  // Subscribe to backend SSE stream
  useEffect(() => {
    const unsub = subscribeAiEvents({
      onEvent: handleSseEvent,
      onConnectionChange: setSseConnected,
    });
    return () => {
      unsub();
      if (mcpPulseTimerRef.current !== null) {
        window.clearTimeout(mcpPulseTimerRef.current);
      }
    };
  }, [handleSseEvent]);

  // Keep stream scrolled to bottom when user is already at bottom
  useEffect(() => {
    const el = streamRef.current;
    if (!el || !pinnedToBottomRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, transactions, approvals]);

  const handleStreamScroll = useCallback(() => {
    const el = streamRef.current;
    if (!el) return;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    pinnedToBottomRef.current = distFromBottom < 42;
  }, []);

  // Transaction map & unattached external MCP transactions
  const txById = useMemo(() => {
    const map = new Map<string, AiTransactionRecord>();
    for (const tx of transactions) map.set(tx.id, tx);
    return map;
  }, [transactions]);

  const attachedTxIds = useMemo(() => {
    const set = new Set<string>();
    for (const msg of messages) {
      if (msg.transaction_ids) {
        for (const id of msg.transaction_ids) set.add(id);
      }
      if (msg.turn_id) {
        for (const tx of transactions) {
          if (tx.turn_id && tx.turn_id === msg.turn_id) set.add(tx.id);
        }
      }
    }
    return set;
  }, [messages, transactions]);

  const externalTransactions = useMemo(
    () =>
      transactions.filter(
        (tx) => tx.source === "external_mcp" && !attachedTxIds.has(tx.id)
      ),
    [transactions, attachedTxIds]
  );

  // Actions: Send / Cancel / Sessions
  const handleSend = useCallback(
    async (overrideText?: string) => {
      const content = (overrideText ?? draft).trim();
      if (!content || isRunning) return;
      setErrorBanner(null);

      let sid = activeSessionIdRef.current;
      if (!sid) {
        try {
          const created = await createAiSessionApi({ title: content.slice(0, 18) });
          sid = created.id;
          setActiveSessionId(sid);
          setSessions((prev) => [
            {
              id: created.id,
              title: created.title,
              driver: created.driver,
              created_at: created.created_at,
              updated_at: created.updated_at,
              message_count: 0,
              running: false,
            },
            ...prev,
          ]);
        } catch (err) {
          setErrorBanner(
            err instanceof Error ? err.message : translate("ai.error.createSession")
          );
          return;
        }
      }

      const selCount =
        contextHint?.selected_note_count ?? status?.selection?.selected_note_ids?.length ?? 0;
      const slotIdx = contextHint?.active_slot_index;
      const ctxTag =
        attachContext && (selCount > 0 || (slotIdx !== null && slotIdx !== undefined))
          ? [
              selCount > 0 ? translate("ai.context.selectedNotesTag", { count: selCount }) : "",
              slotIdx !== null && slotIdx !== undefined
                ? translate("ai.context.slotTag", { index: slotIdx + 1 })
                : "",
            ]
              .filter(Boolean)
              .join(" · ")
          : null;

      if (!overrideText) {
        setDraft("");
        if (composerRef.current) {
          composerRef.current.style.height = "22px";
        }
      }

      const tempUserMsg: AiChatMessage = {
        id: `u_${Date.now().toString(36)}`,
        role: "user",
        content,
        created_at: Date.now(),
        context_hint: ctxTag,
      };
      pinnedToBottomRef.current = true;
      setMessages((prev) => [...prev, tempUserMsg]);
      setIsRunning(true);
      setLiveStatus({ kind: "key", key: "ai.status.sent" });

      try {
        const res = await sendAiMessageApi(sid, {
          content,
          driver: config.active_driver,
          include_selection_context: attachContext,
          context_note: ctxTag ?? undefined,
        });
        if (res.turn_id) {
          setMessages((prev) => {
            if (prev.some((m) => m.role === "assistant" && m.turn_id === res.turn_id)) {
              return prev;
            }
            return [
              ...prev,
              {
                id: res.message_id || `a_${res.turn_id}`,
                role: "assistant",
                content: "",
                thinking: "",
                turn_id: res.turn_id,
                created_at: Date.now(),
                status: "streaming",
                tools: [],
                transaction_ids: [],
              },
            ];
          });
        }
      } catch (err) {
        setIsRunning(false);
        setLiveStatus({ kind: "key", key: "ai.status.sendFailed" });
        setErrorBanner(
          err instanceof Error ? err.message : translate("ai.error.sendMessage")
        );
      }
    },
    [draft, isRunning, attachContext, contextHint, status?.selection, config.active_driver]
  );

  const handleCancelTurn = useCallback(async () => {
    const sid = activeSessionIdRef.current;
    if (!sid) return;
    try {
      await cancelAiTurnApi(sid);
      setIsRunning(false);
      setLiveStatus({ kind: "key", key: "ai.status.cancelled" });
    } catch {
      // Ignore cancel error
    }
  }, []);

  const handleNewSession = useCallback(async () => {
    try {
      const created = await createAiSessionApi({
        title: translate("ai.session.numberedTitle", { num: sessions.length + 1 }),
      });
      setSessions((prev) => [
        {
          id: created.id,
          title: created.title,
          driver: created.driver,
          created_at: created.created_at,
          updated_at: created.updated_at,
          message_count: 0,
          running: false,
        },
        ...prev,
      ]);
      setActiveSessionId(created.id);
      setMessages([]);
      setApprovals([]);
      setErrorBanner(null);
      setIsRunning(false);
      setDrawerOpen(false);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : translate("ai.error.newSession"));
    }
  }, [sessions.length]);

  const handleClearOrDeleteSession = useCallback(async () => {
    const sid = activeSessionIdRef.current;
    if (!sid) {
      setMessages([]);
      return;
    }
    try {
      await deleteAiSessionApi(sid);
      const remaining = sessions.filter((s) => s.id !== sid);
      if (remaining.length > 0) {
        setSessions(remaining);
        await hydrateSession(remaining[0].id);
      } else {
        const fresh = await createAiSessionApi({ title: translate("ai.session.newTitle") });
        setSessions([
          {
            id: fresh.id,
            title: fresh.title,
            driver: fresh.driver,
            created_at: fresh.created_at,
            updated_at: fresh.updated_at,
            message_count: 0,
            running: false,
          },
        ]);
        setActiveSessionId(fresh.id);
        setMessages([]);
        setApprovals([]);
      }
      setErrorBanner(null);
      setIsRunning(false);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : translate("ai.error.clearSession"));
    }
  }, [sessions, hydrateSession]);

  // Step Card Actions
  const handleFocusTx = useCallback((tx: AiTransactionRecord) => {
    const range = tx.affected_range_ticks;
    void dispatchAiUiCommandApi({
      command: "focus_range",
      track_id: tx.affected_track_ids[0] ?? null,
      start_tick: range ? range[0] : 0,
      end_tick: range ? range[1] : null,
      highlight: true,
    }).catch(() => {});
  }, []);

  const handlePlayTx = useCallback((tx: AiTransactionRecord) => {
    const range = tx.affected_range_ticks;
    if (!range) return;
    void dispatchAiUiCommandApi({
      command: "play_range",
      start_tick: range[0],
      end_tick: Math.max(range[1], range[0] + 480),
      loop: false,
      transient: true,
    }).catch(() => {});
  }, []);

  const handleRevertTx = useCallback(
    async (tx: AiTransactionRecord, mode: "single" | "checkpoint") => {
      setBusyTxId(tx.id);
      setCheckpointPromptTxId(null);
      setErrorBanner(null);
      try {
        const res = await revertAiTransactionApi(tx.id, mode);
        if (res.requires_checkpoint) {
          setCheckpointPromptTxId(tx.id);
          return;
        }
        if (Array.isArray(res.transactions)) {
          setTransactions(res.transactions);
        } else {
          const updated = await listAiTransactionsApi();
          setTransactions(updated);
        }
        setLiveStatus({
          kind: "key",
          key: "ai.status.revertedStep",
          params: { title: tx.title || translate("ai.status.stepFallback") },
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : translate("ai.error.revertStep");
        if (mode === "single" && CHECKPOINT_CONFLICT_RE.test(msg)) {
          setCheckpointPromptTxId(tx.id);
        } else {
          setErrorBanner(msg);
        }
      } finally {
        setBusyTxId(null);
      }
    },
    []
  );

  const handleRedoTx = useCallback(async (tx: AiTransactionRecord) => {
    setBusyTxId(tx.id);
    setCheckpointPromptTxId(null);
    setErrorBanner(null);
    try {
      const res = await redoAiTransactionApi(tx.id);
      if (Array.isArray(res.transactions)) {
        setTransactions(res.transactions);
      } else {
        const updated = await listAiTransactionsApi();
        setTransactions(updated);
      }
      setLiveStatus({
        kind: "key",
        key: "ai.status.restoredStep",
        params: { title: tx.title || translate("ai.status.stepFallback") },
      });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : translate("ai.error.restoreStep"));
    } finally {
      setBusyTxId(null);
    }
  }, []);

  const handleResolveApproval = useCallback(
    async (apr: PendingApproval, approved: boolean) => {
      const sid = apr.session_id || activeSessionIdRef.current;
      try {
        await resolveAiApprovalApi(sid, apr.id, approved);
        setApprovals((prev) => prev.filter((a) => a.id !== apr.id));
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : translate("ai.error.approval"));
      }
    },
    []
  );

  const handleRequestMainWindowSave = useCallback(() => {
    if (embedded && onRequestSaveFromEmbedded) {
      onRequestSaveFromEmbedded();
      return;
    }
    channelRef.current?.postMessage({
      type: "request_save",
      senderId: senderIdRef.current,
    } satisfies AiWindowSyncMessage);
  }, [embedded, onRequestSaveFromEmbedded]);

  // Config Actions
  const handleQuickDriverSwitch = useCallback(
    async (driver: AiDriverId) => {
      setDriverMenuOpen(false);
      setCfgDriver(driver);
      try {
        const next = await updateAiConfigApi({ active_driver: driver });
        applyLoadedConfig(next);
        setStatus((prev) => (prev ? { ...prev, active_driver: driver } : prev));
        setLiveStatus({ kind: "driver", driver });
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : translate("ai.error.switchDriver")
        );
      }
    },
    [applyLoadedConfig]
  );

  const handleQuickModelSwitch = useCallback(
    async (driver: AiDriverId, rawModelId: string) => {
      const nextModel = rawModelId.trim();
      if (driver === "api" && !nextModel) return;
      setModelSwitching(true);
      setErrorBanner(null);
      try {
        let patch: AiConfigUpdatePayload;
        if (driver === "api") {
          patch = { api: { model: nextModel } };
        } else if (driver === "antigravity") {
          patch = { antigravity_model: nextModel };
        } else if (driver === "codex") {
          patch = { codex_model: nextModel };
        } else {
          patch = { acp_model: nextModel };
        }
        const nextCfg = await updateAiConfigApi(patch);
        applyLoadedConfig(nextCfg);
        setModelCatalogs((prev) => {
          const cur = prev[driver];
          if (!cur) return prev;
          return {
            ...prev,
            [driver]: {
              ...cur,
              current_model: nextModel || cur.default_model,
            },
          };
        });
        setCustomModelInput("");
        setModelMenuOpen(false);
        setLiveStatus(
          nextModel
            ? {
                kind: "key",
                key: "ai.status.switchedModel",
                params: { model: shortenModelLabel(nextModel) },
              }
            : { kind: "key", key: "ai.status.restoredDefaultModel" }
        );
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : translate("ai.error.switchModel")
        );
      } finally {
        setModelSwitching(false);
      }
    },
    [applyLoadedConfig]
  );

  const handleSaveConfig = useCallback(async () => {
    setCfgSaving(true);
    setCfgFeedback(null);
    try {
      const parsedArgs = cfgAcpArgs
        .trim()
        .split(/\s+/)
        .filter(Boolean);
      const next = await updateAiConfigApi({
        active_driver: cfgDriver,
        api: {
          protocol: cfgProtocol,
          base_url: cfgBaseUrl.trim(),
          model: cfgModel.trim(),
          ...(cfgApiKeyInput.trim() ? { api_key: cfgApiKeyInput.trim() } : {}),
        },
        antigravity_path: cfgAntigravityPath.trim(),
        antigravity_model: cfgAntigravityModel.trim(),
        codex_path: cfgCodexPath.trim(),
        codex_model: cfgCodexModel.trim(),
        acp: {
          command: cfgAcpCommand.trim(),
          args: parsedArgs,
        },
        acp_model: cfgAcpModel.trim(),
      });
      applyLoadedConfig(next);
      setModelCatalogs((prev) => {
        const copy = { ...prev };
        delete copy[cfgDriver];
        return copy;
      });
      setCfgApiKeyInput("");
      setCfgFeedback({ ok: true, key: "ai.feedback.configSaved" });
      void refreshBackendSnapshot();
    } catch (err) {
      setCfgFeedback({
        ok: false,
        ...(err instanceof Error ? { text: err.message } : { key: "ai.error.saveConfig" }),
      });
    } finally {
      setCfgSaving(false);
    }
  }, [
    cfgDriver,
    cfgProtocol,
    cfgBaseUrl,
    cfgModel,
    cfgApiKeyInput,
    cfgAntigravityPath,
    cfgAntigravityModel,
    cfgCodexPath,
    cfgCodexModel,
    cfgAcpCommand,
    cfgAcpArgs,
    cfgAcpModel,
    applyLoadedConfig,
    refreshBackendSnapshot,
  ]);

  const handleClearApiKey = useCallback(async () => {
    setCfgSaving(true);
    setCfgFeedback(null);
    try {
      const next = await updateAiConfigApi({
        api: { clear_api_key: true },
      });
      applyLoadedConfig(next);
      setModelCatalogs((prev) => {
        const copy = { ...prev };
        delete copy.api;
        return copy;
      });
      setCfgApiKeyInput("");
      setCfgFeedback({ ok: true, key: "ai.feedback.keyCleared" });
    } catch (err) {
      setCfgFeedback({
        ok: false,
        ...(err instanceof Error ? { text: err.message } : { key: "ai.error.clearKey" }),
      });
    } finally {
      setCfgSaving(false);
    }
  }, [applyLoadedConfig]);

  const handleToggleMcpFlag = useCallback(
    async (field: "external_mcp_enabled" | "read_only_mode") => {
      const nextVal = !config[field];
      try {
        const next = await updateAiConfigApi({ [field]: nextVal });
        applyLoadedConfig(next);
        setStatus((prev) =>
          prev
            ? {
                ...prev,
                external_mcp_enabled: next.external_mcp_enabled,
                read_only_mode: next.read_only_mode,
              }
            : prev
        );
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : translate("ai.error.updateMcp")
        );
      }
    },
    [config, applyLoadedConfig]
  );

  const copyTextToClipboard = useCallback(async (text: string): Promise<boolean> => {
    if (!text) return false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch {
      // Fall through to legacy textarea copy fallback
    }
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "true");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      ta.style.top = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch {
      return false;
    }
  }, []);

  const handleCopyText = useCallback(
    async (key: string, text: string) => {
      if (!text) return;
      const ok = await copyTextToClipboard(text);
      if (!ok) return;
      setCopiedKey(key);
      if (copiedTimerRef.current !== null) {
        window.clearTimeout(copiedTimerRef.current);
      }
      copiedTimerRef.current = window.setTimeout(() => {
        copiedTimerRef.current = null;
        setCopiedKey((cur) => (cur === key ? null : cur));
      }, 1200);
    },
    [copyTextToClipboard]
  );

  useEffect(() => {
    return () => {
      if (copiedTimerRef.current !== null) {
        window.clearTimeout(copiedTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!selectionCopyMenu) return;
    const dismiss = () => setSelectionCopyMenu(null);
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setSelectionCopyMenu(null);
    };
    window.addEventListener("pointerdown", dismiss);
    window.addEventListener("keydown", onKey);
    window.addEventListener("blur", dismiss);
    return () => {
      window.removeEventListener("pointerdown", dismiss);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", dismiss);
    };
  }, [selectionCopyMenu]);

  // Window chrome controls
  const handleToggleOnTop = useCallback(() => {
    const next = !onTopRef.current;
    setOnTop(next);
    if (!embedded) {
      void window.pywebview?.api?.set_on_top?.(next);
    }
    void emitPrefsToMain({ onTop: next });
  }, [embedded, emitPrefsToMain]);

  const handleToggleTranslucent = useCallback(() => {
    const next = !translucentRef.current;
    setTranslucent(next);
    void emitPrefsToMain({ translucent: next });
  }, [emitPrefsToMain]);

  const handleToggleCollapsed = useCallback(() => {
    const next = !collapsedRef.current;
    if (!embedded && next && window.innerHeight >= 260) {
      expandedHeightRef.current = window.innerHeight;
    }
    setCollapsed(next);
    if (!embedded) {
      void window.pywebview?.api?.set_collapsed?.(next, expandedHeightRef.current);
    }
    void emitPrefsToMain({ collapsed: next, height: expandedHeightRef.current });
  }, [embedded, emitPrefsToMain]);

  const handleClose = useCallback(() => {
    void emitPrefsToMain();
    if (embedded) {
      onCloseEmbedded?.();
      return;
    }
    channelRef.current?.postMessage({
      type: "visibility",
      senderId: senderIdRef.current,
      open: false,
    } satisfies AiWindowSyncMessage);
    if (window.pywebview?.api?.close_window) {
      void window.pywebview.api.close_window();
    } else {
      window.close();
    }
  }, [embedded, emitPrefsToMain, onCloseEmbedded]);

  // Native OS drag (standalone) vs Pointer drag (embedded browser fallback)
  const handleNativeDragMouseDown = useCallback(
    (e: React.MouseEvent<HTMLElement>, allowDoubleClickCollapse: boolean) => {
      if (embedded || e.button !== 0) return;
      const target = e.target as HTMLElement | null;
      if (target?.closest("button, input, textarea, select, [data-no-drag='true']")) {
        return;
      }
      const startDrag = window.pywebview?.api?.start_drag;
      if (typeof startDrag !== "function") return;

      const now = performance.now();
      const prev = lastTopbarDownRef.current;
      const isSecondClick =
        e.detail >= 2 ||
        (allowDoubleClickCollapse &&
          prev !== null &&
          now - prev.time <= 420 &&
          Math.hypot(e.clientX - prev.clientX, e.clientY - prev.clientY) <= 6 &&
          Math.hypot(e.screenX - prev.screenX, e.screenY - prev.screenY) <= 6);

      if (isSecondClick) {
        lastTopbarDownRef.current = null;
        e.preventDefault();
        if (allowDoubleClickCollapse) handleToggleCollapsed();
        return;
      }

      lastTopbarDownRef.current = allowDoubleClickCollapse
        ? {
            time: now,
            clientX: e.clientX,
            clientY: e.clientY,
            screenX: e.screenX,
            screenY: e.screenY,
          }
        : null;

      e.preventDefault();
      dragSyncPendingRef.current = true;
      void startDrag()
        .then((started) => {
          if (!started) dragSyncPendingRef.current = false;
        })
        .catch(() => {
          dragSyncPendingRef.current = false;
        });
    },
    [embedded, handleToggleCollapsed]
  );

  const handleEmbedDragPointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (!embedded || e.button !== 0) return;
      const target = e.target as HTMLElement | null;
      if (target?.closest("button, input, textarea, select, [data-no-drag='true']")) return;

      embedCleanupRef.current?.();
      const startX = e.clientX;
      const startY = e.clientY;
      const originX = embedRectRef.current.x;
      const originY = embedRectRef.current.y;
      setEmbedInteracting(true);

      const onMove = (ev: PointerEvent) => {
        const { vw, vh } = getViewportSize();
        const next = clampEmbedGeometry(
          {
            ...embedRectRef.current,
            x: originX + (ev.clientX - startX),
            y: originY + (ev.clientY - startY),
          },
          vw,
          vh
        );
        embedRectRef.current = next;
        setEmbedRect(next);
      };
      const cleanup = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", cleanup);
        window.removeEventListener("pointercancel", cleanup);
        embedCleanupRef.current = null;
        setEmbedInteracting(false);
        void emitPrefsToMain(embedRectRef.current);
      };
      embedCleanupRef.current = cleanup;
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", cleanup);
      window.addEventListener("pointercancel", cleanup);
    },
    [embedded, emitPrefsToMain]
  );

  const startEmbedResize = useCallback(
    (axis: EmbeddedResizeAxis) => (e: React.PointerEvent<HTMLDivElement>) => {
      if (!embedded || e.button !== 0) return;
      e.stopPropagation();
      embedCleanupRef.current?.();
      const startX = e.clientX;
      const startY = e.clientY;
      const originW = embedRectRef.current.width;
      const originH = embedRectRef.current.height;
      setEmbedInteracting(true);

      const onMove = (ev: PointerEvent) => {
        const { vw, vh } = getViewportSize();
        const prev = embedRectRef.current;
        const maxW = Math.min(EMBED_MAX_W, Math.max(EMBED_MIN_W, vw - 12 - prev.x));
        const maxH = Math.min(EMBED_MAX_H, Math.max(EMBED_MIN_H, vh - 12 - prev.y));
        const nextW =
          axis === "e" || axis === "se"
            ? clampNum(Math.round(originW + (ev.clientX - startX)), EMBED_MIN_W, maxW)
            : prev.width;
        const nextH =
          axis === "s" || axis === "se"
            ? clampNum(Math.round(originH + (ev.clientY - startY)), EMBED_MIN_H, maxH)
            : prev.height;
        const next = { ...prev, width: nextW, height: nextH };
        embedRectRef.current = next;
        setEmbedRect(next);
      };
      const cleanup = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", cleanup);
        window.removeEventListener("pointercancel", cleanup);
        embedCleanupRef.current = null;
        setEmbedInteracting(false);
        void emitPrefsToMain(embedRectRef.current);
      };
      embedCleanupRef.current = cleanup;
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", cleanup);
      window.addEventListener("pointercancel", cleanup);
    },
    [embedded, emitPrefsToMain]
  );

  // Driver readiness helper
  const getDriverReadyState = useCallback(
    (driver: AiDriverId): { ready: boolean; detail: string } => {
      if (driver === "api") {
        const hasBase = Boolean(config.api.base_url.trim());
        const hasModel = Boolean(config.api.model.trim());
        const isLocal =
          config.api.base_url.includes("127.0.0.1") || config.api.base_url.includes("localhost");
        const ready = hasBase && hasModel && (config.api.has_api_key || isLocal);
        return {
          ready,
          detail: ready ? config.api.model || t("ai.ready.apiReady") : t("ai.ready.apiNeedsKey"),
        };
      }
      if (driver === "antigravity") {
        const info = status?.harnesses?.antigravity ?? status?.harnesses?.agy;
        return {
          ready: Boolean(info?.available),
          detail: info?.available ? `v${info.version || "ready"}` : t("ai.ready.agyMissing"),
        };
      }
      if (driver === "codex") {
        const info = status?.harnesses?.codex;
        return {
          ready: Boolean(info?.available),
          detail: info?.available ? `v${info.version || "ready"}` : t("ai.ready.codexMissing"),
        };
      }
      return {
        ready: Boolean(config.acp.command.trim()),
        detail: config.acp.command.trim() || t("ai.ready.acpUnconfigured"),
      };
    },
    [config, status?.harnesses, t]
  );

  const activeDriverReady = getDriverReadyState(config.active_driver);
  const activeCatalog = modelCatalogs[config.active_driver];
  const activeModelLoading = Boolean(modelLoadingMap[config.active_driver]);
  const activeConfiguredModel = getConfiguredModelForDriver(config, config.active_driver);
  const activeEffectiveModel =
    activeConfiguredModel ||
    activeCatalog?.current_model ||
    activeCatalog?.default_model ||
    "";
  const compactModelLabel = activeEffectiveModel
    ? shortenModelLabel(activeEffectiveModel)
    : t("ai.models.defaultLabel");
  const activeCatalogModels = activeCatalog?.models ?? [];
  const customOverrideInList = Boolean(
    activeConfiguredModel && activeCatalogModels.some((m) => m.id === activeConfiguredModel)
  );
  const projectLabel =
    contextHint?.project_name || status?.project_name || t("ai.conn.disconnectedProject");
  const trackLabel = contextHint?.active_track_name || status?.active_track_name || "";
  const isWorkspaceLive = Boolean(embedded || status?.ws_connected || contextHint?.project_id);
  const selCount =
    contextHint?.selected_note_count ?? status?.selection?.selected_note_ids?.length ?? 0;

  const resizeEdges = collapsed ? COLLAPSED_RESIZE_EDGES : ALL_RESIZE_EDGES;
  const legacyDragClass = !embedded && nativeShell && !nativeDrag ? " pywebview-drag-region" : "";

  const shellClasses = [
    "ai-chat-shell",
    embedded ? "is-embedded" : "",
    collapsed ? "is-collapsed" : "",
    translucent && embedded ? "is-translucent" : "",
    translucent && !embedded && !nativeShell ? "is-translucent-web" : "",
    embedInteracting ? "is-interacting" : "",
  ]
    .filter(Boolean)
    .join(" ");

  const embeddedStyle: React.CSSProperties | undefined = embedded
    ? {
        left: `${embedRect.x}px`,
        top: `${embedRect.y}px`,
        width: `${embedRect.width}px`,
        height: collapsed ? undefined : `${embedRect.height}px`,
      }
    : undefined;

  const activeSnippetText =
    snippets?.snippets?.[snippetTab] ?? t("ai.mcp.loadingSnippets");

  return (
    <div
      ref={shellRef}
      className={shellClasses}
      style={embeddedStyle}
      aria-label={t("ai.window.aria")}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onContextMenu={(e) => {
        const targetEl = e.target as HTMLElement | null;
        const tag = targetEl?.tagName;
        if (tag === "TEXTAREA" || tag === "INPUT") {
          setSelectionCopyMenu(null);
          return;
        }
        const selected = window.getSelection()?.toString() ?? "";
        if (!selected.trim()) {
          setSelectionCopyMenu(null);
          return;
        }
        e.preventDefault();
        e.stopPropagation();
        const rect = shellRef.current?.getBoundingClientRect();
        const relX = rect ? e.clientX - rect.left : e.clientX;
        const relY = rect ? e.clientY - rect.top : e.clientY;
        const maxW = rect ? rect.width : window.innerWidth;
        const maxH = rect ? rect.height : window.innerHeight;
        setSelectionCopyMenu({
          x: Math.min(maxW - 44, Math.max(8, relX + 4)),
          y: Math.min(maxH - 40, Math.max(8, relY + 4)),
          text: selected,
        });
      }}
    >
      <div
        className={`ai-ribbon${isRunning ? " is-running" : ""}${legacyDragClass}`}
        aria-hidden="true"
        onMouseDown={(e) => handleNativeDragMouseDown(e, true)}
      />

      {/* Frameless Draggable Topbar */}
      <div
        className={`ai-topbar${legacyDragClass}`}
        onMouseDown={(e) => handleNativeDragMouseDown(e, true)}
        onPointerDown={embedded ? handleEmbedDragPointerDown : undefined}
        onDoubleClick={(e) => {
          if (!embedded && hasNativeWindowDrag()) return;
          if (
            (e.target as HTMLElement).closest(
              "button, input, textarea, select, [data-no-drag='true']"
            )
          ) {
            return;
          }
          handleToggleCollapsed();
        }}
      >
        <div
          className={`ai-drag-zone${legacyDragClass}`}
          data-tip={t("ai.topbar.dragTip")}
        >
          <span className="ai-grip" aria-hidden="true">
            <IconGrip size={11} />
          </span>
          <span
            className={`ai-brand-badge ${isRunning ? "is-running" : ""}`}
            aria-hidden="true"
          >
            <IconAiStudio size={13} />
          </span>
          <div className="ai-collapsed-status">
            {isRunning && collapsed ? (
              <span className="ai-eq-bars mini" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
            ) : (
              <span
                className={`ai-status-dot ${
                  isRunning ? "busy" : isWorkspaceLive ? "ready" : "offline"
                }`}
              />
            )}
            <span className="ai-collapsed-text">
              {collapsed
                ? isRunning
                  ? `${liveStatusLine} · ${formatElapsedTimer(elapsedSec)}`
                  : liveStatusLine
                : t("windows.aiTitle")}
            </span>
          </div>
        </div>

        <div className="ai-topbar-actions" data-no-drag="true">
          {/* Driver Quick Switcher */}
          <div className="ai-driver-anchor" ref={driverMenuRef}>
            <button
              type="button"
              className={`ai-driver-pill ${driverMenuOpen ? "open" : ""}`}
              aria-label={t("ai.topbar.switchDriverAria")}
              data-tip={t("ai.topbar.switchDriverTip", {
                driver: t(DRIVER_META[config.active_driver].labelKey),
                detail: activeDriverReady.detail,
              })}
              onClick={() => {
                setModelMenuOpen(false);
                setDriverMenuOpen((v) => !v);
              }}
            >
              <span
                className={`ai-status-dot ${
                  isRunning ? "busy" : activeDriverReady.ready ? "ready" : "warn"
                }`}
              />
              <span>{DRIVER_META[config.active_driver].short}</span>
            </button>

            {driverMenuOpen && (
              <div className="ai-driver-menu">
                {(["api", "antigravity", "codex", "acp"] as AiDriverId[]).map((drv) => {
                  const st = getDriverReadyState(drv);
                  return (
                    <button
                      key={drv}
                      type="button"
                      className={`ai-driver-option ${config.active_driver === drv ? "active" : ""}`}
                      onClick={() => void handleQuickDriverSwitch(drv)}
                    >
                      <span className="ai-driver-option-left">
                        <span className={`ai-status-dot ${st.ready ? "ready" : "warn"}`} />
                        <span>{t(DRIVER_META[drv].labelKey)}</span>
                      </span>
                      <span className="ai-driver-option-ver">{st.detail}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <button
            type="button"
            className={`ai-icon-btn ${drawerOpen ? "active" : ""}`}
            aria-label={t("ai.topbar.drawerAria")}
            data-tip={drawerOpen ? t("ai.topbar.drawerCloseTip") : t("ai.topbar.drawerOpenTip")}
            onClick={() => setDrawerOpen((v) => !v)}
          >
            <IconSliders size={13.5} />
          </button>

          <span className="ai-sep" aria-hidden="true" />

          {!embedded && (
            <button
              type="button"
              className={`ai-icon-btn ${onTop ? "active" : ""}`}
              aria-label={onTop ? t("ai.topbar.unpinAria") : t("ai.topbar.pinAria")}
              aria-pressed={onTop}
              data-tip={onTop ? t("ai.topbar.unpinTip") : t("ai.topbar.pinTip")}
              onClick={handleToggleOnTop}
            >
              <IconPin size={13.5} active={onTop} />
            </button>
          )}

          <button
            type="button"
            className={`ai-icon-btn ${translucent ? "active" : ""}`}
            aria-label={t("ai.topbar.translucentAria")}
            aria-pressed={translucent}
            data-tip={
              translucent ? t("ai.topbar.translucentOnTip") : t("ai.topbar.translucentOffTip")
            }
            onClick={handleToggleTranslucent}
          >
            <IconTranslucent size={13.5} active={translucent} />
          </button>

          <button
            type="button"
            className={`ai-icon-btn ${collapsed ? "active" : ""}`}
            aria-label={collapsed ? t("ai.topbar.expandAria") : t("ai.topbar.collapseAria")}
            aria-pressed={collapsed}
            data-tip={collapsed ? t("ai.topbar.expandTip") : t("ai.topbar.collapseTip")}
            onClick={handleToggleCollapsed}
          >
            <IconRollToggle size={13.5} collapsed={collapsed} />
          </button>

          <button
            type="button"
            className="ai-icon-btn close"
            aria-label={t("ai.topbar.closeAria")}
            data-tip={t("ai.topbar.closeTip")}
            onClick={handleClose}
          >
            <IconWinClose size={12.5} />
          </button>
        </div>
      </div>

      {!collapsed && (
        <>
          {/* Session & Workspace Status Strip */}
          <div className="ai-session-strip">
            <div className="ai-conn-group">
              <div
                className="ai-conn-pill"
                data-tip={
                  isWorkspaceLive
                    ? sseConnected
                      ? t("ai.conn.liveConnectedSse")
                      : t("ai.conn.liveConnected")
                    : t("ai.conn.waitingWorkspace")
                }
              >
                <span className={`ai-status-dot ${isWorkspaceLive ? "ready" : "offline"}`} />
                <span className="ai-conn-label">{projectLabel}</span>
                {trackLabel && <span className="ai-conn-track">/ {trackLabel}</span>}
              </div>

              <button
                type="button"
                className={`ai-mcp-badge ${
                  config.read_only_mode
                    ? "readonly"
                    : config.external_mcp_enabled
                      ? "active"
                      : ""
                }`}
                data-tip={
                  config.read_only_mode
                    ? t("ai.mcp.badgeReadOnlyTip")
                    : config.external_mcp_enabled
                      ? t("ai.mcp.badgeActiveTip")
                      : t("ai.mcp.badgeOffTip")
                }
                onClick={() => {
                  setDrawerTab("mcp");
                  setDrawerOpen(true);
                }}
              >
                <span
                  className={`ai-status-dot ${
                    externalMcpPulse
                      ? "busy"
                      : config.read_only_mode
                        ? "warn"
                        : config.external_mcp_enabled
                          ? "ready"
                          : ""
                  }`}
                />
                <span>{config.read_only_mode ? "RO" : "MCP"}</span>
              </button>
            </div>

            <div className="ai-session-controls">
              {sessions.length > 1 && (
                <select
                  className="ai-session-select"
                  aria-label={t("ai.session.selectAria")}
                  value={activeSessionId}
                  onChange={(e) => {
                    setDrawerOpen(false);
                    void hydrateSession(e.target.value);
                  }}
                >
                  {sessions.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.title || t("ai.session.defaultOption")}
                    </option>
                  ))}
                </select>
              )}

              <button
                type="button"
                className="ai-icon-btn"
                aria-label={t("ai.session.newAria")}
                data-tip={t("ai.session.newTip")}
                onClick={() => void handleNewSession()}
              >
                <IconPlus size={13} />
              </button>
              <button
                type="button"
                className={`ai-icon-btn ${drawerOpen && drawerTab === "history" ? "active" : ""}`}
                aria-label={t("ai.session.historyAria")}
                data-tip={t("ai.session.historyTip", { count: transactions.length })}
                onClick={() => {
                  if (drawerOpen && drawerTab === "history") {
                    setDrawerOpen(false);
                  } else {
                    setDrawerTab("history");
                    setDrawerOpen(true);
                  }
                }}
              >
                <IconHistoryClock size={13} />
              </button>
              <button
                type="button"
                className="ai-icon-btn danger"
                aria-label={t("ai.session.clearAria")}
                data-tip={
                  sessions.length > 1 ? t("ai.session.deleteTip") : t("ai.session.clearTip")
                }
                onClick={() => void handleClearOrDeleteSession()}
              >
                <IconTrash size={12.5} />
              </button>
            </div>
          </div>

          <div className="ai-body">
            {drawerOpen ? (
              /* Inline 3-Tab Config / MCP / History Drawer */
              <div className="ai-drawer">
                <div className="ai-drawer-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={drawerTab === "driver"}
                    className={`ai-drawer-tab ${drawerTab === "driver" ? "active" : ""}`}
                    onClick={() => setDrawerTab("driver")}
                  >
                    <IconCpuDriver size={12.5} />
                    <span>{t("ai.drawer.tabDriver")}</span>
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={drawerTab === "mcp"}
                    className={`ai-drawer-tab ${drawerTab === "mcp" ? "active" : ""}`}
                    onClick={() => setDrawerTab("mcp")}
                  >
                    <IconMcpBridge size={12.5} />
                    <span>{t("ai.drawer.tabMcp")}</span>
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={drawerTab === "history"}
                    className={`ai-drawer-tab ${drawerTab === "history" ? "active" : ""}`}
                    onClick={() => setDrawerTab("history")}
                  >
                    <IconHistoryClock size={12.5} />
                    <span>{t("ai.drawer.tabHistory", { count: transactions.length })}</span>
                  </button>
                </div>

                <div className="ai-drawer-scroll">
                  {drawerTab === "driver" && (
                    <>
                      <div className="ai-cfg-section">
                        <div className="ai-cfg-head">
                          <span className="ai-cfg-title">{t("ai.cfg.driverSourceTitle")}</span>
                          <button
                            type="button"
                            className="ai-icon-btn"
                            aria-label={t("ai.cfg.redetectAria")}
                            data-tip={t("ai.cfg.redetectTip")}
                            onClick={() => void refreshBackendSnapshot(true)}
                          >
                            <IconRefresh size={12.5} />
                          </button>
                        </div>

                        <div className="ai-driver-grid">
                          {(["api", "antigravity", "codex", "acp"] as AiDriverId[]).map((drv) => {
                            const readyInfo = getDriverReadyState(drv);
                            return (
                              <button
                                key={drv}
                                type="button"
                                className={`ai-driver-card ${cfgDriver === drv ? "active" : ""}`}
                                onClick={() => setCfgDriver(drv)}
                              >
                                <div className="ai-driver-card-top">
                                  <span>{t(DRIVER_META[drv].labelKey)}</span>
                                  <span
                                    className={`ai-status-dot ${
                                      readyInfo.ready ? "ready" : "warn"
                                    }`}
                                  />
                                </div>
                                <span className="ai-driver-card-sub">{readyInfo.detail}</span>
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      {cfgDriver === "api" && (
                        <div className="ai-cfg-section">
                          <div className="ai-cfg-title">{t("ai.cfg.directApiTitle")}</div>

                          <div className="ai-field">
                            <span className="ai-field-label">{t("ai.cfg.protocolLabel")}</span>
                            <div className="ai-seg-row">
                              {(
                                [
                                  { id: "openai_compat", label: t("ai.cfg.protocolOpenAi") },
                                  { id: "anthropic", label: "Anthropic" },
                                  { id: "gemini", label: "Gemini" },
                                ] as Array<{ id: AiApiProtocol; label: string }>
                              ).map((opt) => (
                                <button
                                  key={opt.id}
                                  type="button"
                                  className={`ai-seg-btn ${cfgProtocol === opt.id ? "active" : ""}`}
                                  onClick={() => setCfgProtocol(opt.id)}
                                >
                                  {opt.label}
                                </button>
                              ))}
                            </div>
                          </div>

                          <label className="ai-field">
                            <span className="ai-field-label">{t("ai.cfg.baseUrlLabel")}</span>
                            <input
                              type="text"
                              className="ai-input"
                              placeholder="https://api.openai.com/v1"
                              value={cfgBaseUrl}
                              onChange={(e) => setCfgBaseUrl(e.target.value)}
                            />
                          </label>

                          <DrawerModelField
                            key="model_field_api"
                            label={t("ai.cfg.modelLabel")}
                            placeholder="gpt-4o / claude-sonnet-4-5 / gemini-2.5-pro"
                            value={cfgModel}
                            onChange={setCfgModel}
                            catalog={modelCatalogs.api}
                            loading={Boolean(modelLoadingMap.api)}
                            onEnsureLoaded={() => {
                              if (!modelCatalogs.api) {
                                void fetchModelsForDriver("api", false);
                              }
                            }}
                            onRefresh={() => void fetchModelsForDriver("api", true)}
                          />

                          <div className="ai-field">
                            <span className="ai-field-label">
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                                <IconKey size={11} />
                                <span>{t("ai.cfg.apiKeyLabel")}</span>
                              </span>
                              {config.api.has_api_key && (
                                <span style={{ color: "var(--success)" }}>
                                  {config.api.api_key_masked || t("ai.cfg.apiKeySaved")}
                                </span>
                              )}
                            </span>
                            <div className="ai-input-row">
                              <input
                                type={cfgShowApiKey ? "text" : "password"}
                                className="ai-input"
                                placeholder={
                                  config.api.has_api_key
                                    ? t("ai.cfg.apiKeyKeepPlaceholder")
                                    : t("ai.cfg.apiKeyPlaceholder")
                                }
                                value={cfgApiKeyInput}
                                onChange={(e) => setCfgApiKeyInput(e.target.value)}
                              />
                              <button
                                type="button"
                                className="ai-icon-btn"
                                aria-label={t("ai.cfg.toggleKeyVisAria")}
                                data-tip={
                                  cfgShowApiKey
                                    ? t("ai.cfg.hideInputTip")
                                    : t("ai.cfg.showInputTip")
                                }
                                onClick={() => setCfgShowApiKey((v) => !v)}
                              >
                                {cfgShowApiKey ? <IconEyeOff size={13} /> : <IconEye size={13} />}
                              </button>
                              {config.api.has_api_key && (
                                <button
                                  type="button"
                                  className="ai-icon-btn danger"
                                  aria-label={t("ai.cfg.clearKeyAria")}
                                  data-tip={t("ai.cfg.clearKeyTip")}
                                  onClick={() => void handleClearApiKey()}
                                >
                                  <IconTrash size={12.5} />
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      )}

                      {cfgDriver === "antigravity" && (
                        <div className="ai-cfg-section">
                          <div className="ai-cfg-title">Antigravity ACP (agy)</div>
                          <div className="ai-toggle-sub">
                            {t("ai.cfg.autoDetectedPath", {
                              path:
                                status?.harnesses?.antigravity?.path ||
                                status?.harnesses?.agy?.path ||
                                t("ai.cfg.agyNotFoundPath"),
                            })}
                          </div>
                          <label className="ai-field">
                            <span className="ai-field-label">
                              {t("ai.cfg.customExePathLabel")}
                            </span>
                            <input
                              type="text"
                              className="ai-input"
                              placeholder={t("ai.cfg.agyPathPlaceholder")}
                              value={cfgAntigravityPath}
                              onChange={(e) => setCfgAntigravityPath(e.target.value)}
                            />
                          </label>
                          <DrawerModelField
                            key="model_field_antigravity"
                            label={t("ai.cfg.modelOptionalLabel")}
                            placeholder={t("ai.cfg.agyModelPlaceholder")}
                            value={cfgAntigravityModel}
                            onChange={setCfgAntigravityModel}
                            catalog={modelCatalogs.antigravity}
                            loading={Boolean(modelLoadingMap.antigravity)}
                            allowDefaultOption
                            onEnsureLoaded={() => {
                              if (!modelCatalogs.antigravity) {
                                void fetchModelsForDriver("antigravity", false);
                              }
                            }}
                            onRefresh={() => void fetchModelsForDriver("antigravity", true)}
                          />
                        </div>
                      )}

                      {cfgDriver === "codex" && (
                        <div className="ai-cfg-section">
                          <div className="ai-cfg-title">Codex App-Server</div>
                          <div className="ai-toggle-sub">
                            {t("ai.cfg.autoDetectedPath", {
                              path:
                                status?.harnesses?.codex?.path ||
                                t("ai.cfg.codexNotFoundPath"),
                            })}
                          </div>
                          <label className="ai-field">
                            <span className="ai-field-label">
                              {t("ai.cfg.customExePathLabel")}
                            </span>
                            <input
                              type="text"
                              className="ai-input"
                              placeholder={t("ai.cfg.codexPathPlaceholder")}
                              value={cfgCodexPath}
                              onChange={(e) => setCfgCodexPath(e.target.value)}
                            />
                          </label>
                          <DrawerModelField
                            key="model_field_codex"
                            label={t("ai.cfg.modelOverrideLabel")}
                            placeholder={t("ai.cfg.codexModelPlaceholder")}
                            value={cfgCodexModel}
                            onChange={setCfgCodexModel}
                            catalog={modelCatalogs.codex}
                            loading={Boolean(modelLoadingMap.codex)}
                            allowDefaultOption
                            onEnsureLoaded={() => {
                              if (!modelCatalogs.codex) {
                                void fetchModelsForDriver("codex", false);
                              }
                            }}
                            onRefresh={() => void fetchModelsForDriver("codex", true)}
                          />
                        </div>
                      )}

                      {cfgDriver === "acp" && (
                        <div className="ai-cfg-section">
                          <div className="ai-cfg-title">{t("ai.cfg.acpTitle")}</div>
                          <label className="ai-field">
                            <span className="ai-field-label">{t("ai.cfg.acpCommandLabel")}</span>
                            <input
                              type="text"
                              className="ai-input"
                              placeholder={t("ai.cfg.acpCommandPlaceholder")}
                              value={cfgAcpCommand}
                              onChange={(e) => setCfgAcpCommand(e.target.value)}
                            />
                          </label>
                          <label className="ai-field">
                            <span className="ai-field-label">{t("ai.cfg.acpArgsLabel")}</span>
                            <input
                              type="text"
                              className="ai-input"
                              placeholder="--stdio"
                              value={cfgAcpArgs}
                              onChange={(e) => setCfgAcpArgs(e.target.value)}
                            />
                          </label>
                          <DrawerModelField
                            key="model_field_acp"
                            label={t("ai.cfg.modelOverrideLabel")}
                            placeholder={t("ai.cfg.acpModelPlaceholder")}
                            value={cfgAcpModel}
                            onChange={setCfgAcpModel}
                            catalog={modelCatalogs.acp}
                            loading={Boolean(modelLoadingMap.acp)}
                            allowDefaultOption
                            onEnsureLoaded={() => {
                              if (!modelCatalogs.acp) {
                                void fetchModelsForDriver("acp", false);
                              }
                            }}
                            onRefresh={() => void fetchModelsForDriver("acp", true)}
                          />
                        </div>
                      )}

                      <div className="ai-cfg-footer">
                        <span
                          className={`ai-save-feedback ${cfgFeedback && !cfgFeedback.ok ? "err" : ""}`}
                        >
                          {cfgFeedback
                            ? cfgFeedback.key
                              ? t(cfgFeedback.key)
                              : cfgFeedback.text || ""
                            : ""}
                        </span>
                        <button
                          type="button"
                          className="ai-mini-btn primary"
                          disabled={cfgSaving}
                          onClick={() => void handleSaveConfig()}
                        >
                          <IconCheck size={12} />
                          <span>{cfgSaving ? t("ai.cfg.saving") : t("ai.cfg.applyBtn")}</span>
                        </button>
                      </div>
                    </>
                  )}

                  {drawerTab === "mcp" && (
                    <>
                      <div className="ai-cfg-section">
                        <div className="ai-toggle-row">
                          <div className="ai-toggle-text">
                            <span className="ai-toggle-title">{t("ai.mcp.bridgeTitle")}</span>
                            <span className="ai-toggle-sub">{t("ai.mcp.bridgeDesc")}</span>
                          </div>
                          <button
                            type="button"
                            role="switch"
                            aria-checked={config.external_mcp_enabled}
                            className={`ai-switch ${config.external_mcp_enabled ? "on" : ""}`}
                            onClick={() => void handleToggleMcpFlag("external_mcp_enabled")}
                          >
                            <span className="ai-switch-knob" />
                          </button>
                        </div>

                        <div className="ai-toggle-row">
                          <div className="ai-toggle-text">
                            <span className="ai-toggle-title">{t("ai.mcp.readOnlyTitle")}</span>
                            <span className="ai-toggle-sub">{t("ai.mcp.readOnlyDesc")}</span>
                          </div>
                          <button
                            type="button"
                            role="switch"
                            aria-checked={config.read_only_mode}
                            className={`ai-switch ${config.read_only_mode ? "on" : ""}`}
                            onClick={() => void handleToggleMcpFlag("read_only_mode")}
                          >
                            <span className="ai-switch-knob" />
                          </button>
                        </div>
                      </div>

                      <div className="ai-cfg-section">
                        <div className="ai-cfg-head">
                          <span className="ai-cfg-title">{t("ai.mcp.endpointTitle")}</span>
                          <button
                            type="button"
                            className={`ai-icon-btn ${copiedKey === "url" ? "flash-ok" : ""}`}
                            aria-label={t("ai.mcp.copyUrlAria")}
                            data-tip={t("ai.mcp.copyUrlTip")}
                            onClick={() =>
                              void handleCopyText(
                                "url",
                                snippets?.mcp_url || status?.mcp_url || ""
                              )
                            }
                          >
                            {copiedKey === "url" ? (
                              <IconCheck size={12.5} />
                            ) : (
                              <IconClipboard size={12.5} />
                            )}
                          </button>
                        </div>
                        <div className="ai-snippet-box" style={{ maxHeight: 46 }}>
                          {snippets?.mcp_url || status?.mcp_url || "http://127.0.0.1:<port>/api/ai/mcp"}
                        </div>
                      </div>

                      <div className="ai-cfg-section">
                        <div className="ai-cfg-head">
                          <span className="ai-cfg-title">{t("ai.mcp.snippetTitle")}</span>
                          <button
                            type="button"
                            className={`ai-icon-btn ${copiedKey === "snippet" ? "flash-ok" : ""}`}
                            aria-label={t("ai.mcp.copySnippetAria")}
                            data-tip={t("ai.mcp.copySnippetTip")}
                            onClick={() => void handleCopyText("snippet", activeSnippetText)}
                          >
                            {copiedKey === "snippet" ? (
                              <IconCheck size={12.5} />
                            ) : (
                              <IconClipboard size={12.5} />
                            )}
                          </button>
                        </div>

                        <div className="ai-seg-row">
                          {(
                            [
                              { id: "antigravity", label: "Antigravity" },
                              { id: "codex", label: "Codex" },
                              { id: "generic", label: t("ai.mcp.tabGeneric") },
                            ] as Array<{ id: SnippetTab; label: string }>
                          ).map((tab) => (
                            <button
                              key={tab.id}
                              type="button"
                              className={`ai-seg-btn ${snippetTab === tab.id ? "active" : ""}`}
                              onClick={() => setSnippetTab(tab.id)}
                            >
                              {tab.label}
                            </button>
                          ))}
                        </div>

                        <pre className="ai-snippet-box">{activeSnippetText}</pre>
                      </div>
                    </>
                  )}

                  {drawerTab === "history" && (
                    <>
                      {transactions.length === 0 ? (
                        <div className="ai-history-empty">{t("ai.history.empty")}</div>
                      ) : (
                        [...transactions].reverse().map((tx) => (
                          <StepTransactionCard
                            key={tx.id}
                            tx={tx}
                            busyTxId={busyTxId}
                            checkpointPromptTxId={checkpointPromptTxId}
                            showCheckpointAction
                            onFocus={handleFocusTx}
                            onPlay={handlePlayTx}
                            onRevertSingle={(txItem) => void handleRevertTx(txItem, "single")}
                            onRevertCheckpoint={(txItem) =>
                              void handleRevertTx(txItem, "checkpoint")
                            }
                            onRedo={(txItem) => void handleRedoTx(txItem)}
                          />
                        ))
                      )}
                    </>
                  )}
                </div>
              </div>
            ) : (
              /* Main Chat Stream + Composer */
              <>
                <div
                  ref={streamRef}
                  className="ai-stream"
                  onScroll={handleStreamScroll}
                >
                  {messages.length === 0 && externalTransactions.length === 0 && (
                    <div className="ai-empty-state">
                      <div className="ai-empty-orb">
                        <IconAiStudio size={20} />
                      </div>
                      <div className="ai-empty-meta">
                        <span
                          className={`ai-status-dot ${
                            activeDriverReady.ready ? "ready" : "warn"
                          }`}
                        />
                        <span>
                          {t(DRIVER_META[config.active_driver].labelKey)} ·{" "}
                          {activeDriverReady.detail}
                        </span>
                      </div>
                      <div className="ai-quick-prompts">
                        {QUICK_PROMPTS.map((q) => (
                          <button
                            key={q.labelKey}
                            type="button"
                            className="ai-quick-chip"
                            onClick={() => void handleSend(t(q.promptKey))}
                          >
                            {t(q.labelKey)}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {messages.map((msg) => {
                    if (msg.role === "user") {
                      return (
                        <div key={msg.id} className="ai-msg-row role-user">
                          <div className="ai-user-bubble">
                            {msg.context_hint && (
                              <div className="ai-user-ctx-tag">
                                <IconContextLink size={10} />
                                <span>{msg.context_hint}</span>
                              </div>
                            )}
                            <div>{msg.content}</div>
                          </div>
                        </div>
                      );
                    }

                    const turnTxList: AiTransactionRecord[] = [];
                    const seenTx = new Set<string>();
                    if (msg.transaction_ids) {
                      for (const tid of msg.transaction_ids) {
                        const hit = txById.get(tid);
                        if (hit && !seenTx.has(hit.id)) {
                          seenTx.add(hit.id);
                          turnTxList.push(hit);
                        }
                      }
                    }
                    if (msg.turn_id) {
                      for (const tx of transactions) {
                        if (tx.turn_id === msg.turn_id && !seenTx.has(tx.id)) {
                          seenTx.add(tx.id);
                          turnTxList.push(tx);
                        }
                      }
                    }

                    const isThinkingOpen = Boolean(expandedThinking[msg.id]);
                    const isRetryOpen = Boolean(expandedRetries[msg.id]);
                    const isSchemaOpen = Boolean(expandedSchemas[msg.id]);
                    const rawTools = msg.tools ?? [];
                    const isMsgStreaming =
                      msg.status === "streaming" || rawTools.some((t) => isToolRunning(t.status));
                    const schemaNames: string[] = [];
                    const seenSchemaSet = new Set<string>();
                    const nonSchemaTools: ToolExecutionRecord[] = [];
                    for (const t of rawTools) {
                      const schemaName = getSchemaReadToolName(t);
                      if (schemaName) {
                        if (!seenSchemaSet.has(schemaName)) {
                          seenSchemaSet.add(schemaName);
                          schemaNames.push(schemaName);
                        }
                        continue;
                      }
                      nonSchemaTools.push(t);
                    }
                    let lastSuccessIdx = -1;
                    for (let ti = 0; ti < nonSchemaTools.length; ti++) {
                      if (isToolOk(nonSchemaTools[ti].status)) {
                        lastSuccessIdx = ti;
                      }
                    }
                    const turnFinishedCleanly =
                      !isMsgStreaming &&
                      msg.status !== "error" &&
                      msg.status !== "cancelled" &&
                      !msg.error;
                    const isTurnSucceededWithSteps = turnFinishedCleanly && turnTxList.length > 0;
                    const foldedRetryRaw: ToolExecutionRecord[] = [];
                    const visibleRawTools: ToolExecutionRecord[] = [];
                    for (let ti = 0; ti < nonSchemaTools.length; ti++) {
                      const t = nonSchemaTools[ti];
                      if (isToolError(t.status)) {
                        const recoveredLater =
                          ti < lastSuccessIdx || isTurnSucceededWithSteps || turnFinishedCleanly;
                        if (recoveredLater) {
                          foldedRetryRaw.push(t);
                        } else {
                          visibleRawTools.push(t);
                        }
                      } else if (
                        isToolRunning(t.status) ||
                        (!isTurnSucceededWithSteps && turnTxList.length === 0)
                      ) {
                        visibleRawTools.push(t);
                      }
                    }
                    const groupedRetryTools = aggregateToolRows(
                      foldedRetryRaw,
                      t("ai.tool.validationFailedRetried")
                    );
                    const groupedVisibleTools = aggregateToolRows(
                      visibleRawTools,
                      t("ai.tool.validationFailedRetrying")
                    );

                    return (
                      <div key={msg.id} className="ai-msg-row role-assistant">
                        {msg.thinking && (
                          <div
                            className={`ai-thinking-box ${
                              isMsgStreaming && !msg.content ? "is-active" : ""
                            }`.trim()}
                          >
                            <button
                              type="button"
                              className="ai-thinking-toggle"
                              onClick={() =>
                                setExpandedThinking((prev) => ({
                                  ...prev,
                                  [msg.id]: !prev[msg.id],
                                }))
                              }
                            >
                              <span className="ai-thinking-left">
                                <IconThinking size={12} />
                                <span>
                                  {msg.status === "streaming" && !msg.content
                                    ? t("ai.thinking.active")
                                    : t("ai.thinking.done")}
                                </span>
                              </span>
                              <IconChevron size={11.5} collapsed={!isThinkingOpen} />
                            </button>
                            {isThinkingOpen && (
                              <div className="ai-thinking-content">{msg.thinking}</div>
                            )}
                          </div>
                        )}

                        {schemaNames.length > 0 && (
                          <div className="ai-schema-collapse">
                            <button
                              type="button"
                              className="ai-schema-toggle"
                              onClick={() =>
                                setExpandedSchemas((prev) => ({
                                  ...prev,
                                  [msg.id]: !prev[msg.id],
                                }))
                              }
                            >
                              <span className="ai-tool-left">
                                <span className="ai-tool-icon-ok">
                                  <IconCheck size={11} />
                                </span>
                                <span>
                                  {t("ai.schema.loaded", { count: schemaNames.length })}
                                </span>
                              </span>
                              <IconChevron size={11} collapsed={!isSchemaOpen} />
                            </button>
                            {isSchemaOpen && (
                              <div className="ai-schema-list">
                                {schemaNames.map((sn) => (
                                  <span key={sn} className="ai-schema-chip">
                                    {sn}
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {foldedRetryRaw.length > 0 && (
                          <div className="ai-retry-collapse">
                            <button
                              type="button"
                              className={`ai-retry-toggle ${isRetryOpen ? "open" : ""}`}
                              data-tip={
                                isRetryOpen
                                  ? t("ai.retry.collapseTip")
                                  : t("ai.retry.expandTip")
                              }
                              onClick={() =>
                                setExpandedRetries((prev) => ({
                                  ...prev,
                                  [msg.id]: !prev[msg.id],
                                }))
                              }
                            >
                              <span className="ai-retry-left">
                                <span className="ai-retry-icon">
                                  <IconAlertCircle size={11.5} />
                                </span>
                                <span>
                                  {t("ai.retry.count", { count: foldedRetryRaw.length })}
                                </span>
                              </span>
                              <IconChevron size={11} collapsed={!isRetryOpen} />
                            </button>
                            {isRetryOpen && (
                              <div className="ai-retry-list">
                                {groupedRetryTools.map((g) => (
                                  <div key={g.key} className="ai-retry-item">
                                    <div className="ai-retry-item-head">
                                      <span className="ai-tool-icon-err">
                                        <IconAlertCircle size={11} />
                                      </span>
                                      <span className="ai-tool-name">{g.name}</span>
                                      {g.count > 1 && (
                                        <span className="ai-tool-repeat-pill amber">
                                          ×{g.count}
                                        </span>
                                      )}
                                    </div>
                                    {g.detail && (
                                      <div className="ai-tool-err-detail" title={g.detail}>
                                        {g.detail}
                                      </div>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {groupedVisibleTools.length > 0 && (
                          <div className="ai-tool-list">
                            {groupedVisibleTools.map((g) => (
                              <div
                                key={g.key}
                                className={`ai-tool-row ${g.isError ? "status-error" : ""}`}
                              >
                                <div className="ai-tool-row-main">
                                  <span className="ai-tool-left">
                                    {isToolRunning(g.record.status) ? (
                                      <span className="ai-tool-spinner" />
                                    ) : g.isError ? (
                                      <span className="ai-tool-icon-err">
                                        <IconAlertCircle size={12} />
                                      </span>
                                    ) : isToolOk(g.record.status) ? (
                                      <span className="ai-tool-icon-ok">
                                        <IconCheck size={12} />
                                      </span>
                                    ) : (
                                      <IconToolNode size={12} />
                                    )}
                                    <span className="ai-tool-name">{g.name}</span>
                                    {g.count > 1 && (
                                      <span className="ai-tool-repeat-pill">×{g.count}</span>
                                    )}
                                  </span>
                                  {!g.isError && g.detail && (
                                    <span className="ai-tool-summary" title={g.detail}>
                                      {g.detail}
                                    </span>
                                  )}
                                </div>
                                {g.isError && g.detail && (
                                  <div className="ai-tool-err-detail" title={g.detail}>
                                    {g.detail}
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        )}

                        {turnTxList.map((tx) => (
                          <StepTransactionCard
                            key={tx.id}
                            tx={tx}
                            busyTxId={busyTxId}
                            checkpointPromptTxId={checkpointPromptTxId}
                            onFocus={handleFocusTx}
                            onPlay={handlePlayTx}
                            onRevertSingle={(t) => void handleRevertTx(t, "single")}
                            onRevertCheckpoint={(t) => void handleRevertTx(t, "checkpoint")}
                            onRedo={(t) => void handleRedoTx(t)}
                          />
                        ))}

                        {msg.content && <CleanMarkdown text={msg.content} />}

                        {msg.error && (
                          <div className="ai-error-banner">
                            <IconAlertCircle size={13} />
                            <span>{msg.error}</span>
                          </div>
                        )}
                      </div>
                    );
                  })}

                  {/* External MCP Live Transaction Cards */}
                  {externalTransactions.map((tx) => (
                    <StepTransactionCard
                      key={tx.id}
                      tx={tx}
                      busyTxId={busyTxId}
                      checkpointPromptTxId={checkpointPromptTxId}
                      onFocus={handleFocusTx}
                      onPlay={handlePlayTx}
                      onRevertSingle={(t) => void handleRevertTx(t, "single")}
                      onRevertCheckpoint={(t) => void handleRevertTx(t, "checkpoint")}
                      onRedo={(t) => void handleRedoTx(t)}
                    />
                  ))}

                  {/* Pending Approvals / Save Confirmations */}
                  {approvals.map((apr) => {
                    const isSaveRequest =
                      apr.tool_name === "request_user_save" ||
                      apr.tool_name === "request_save_confirmation";
                    return (
                      <div key={apr.id} className="ai-approval-card">
                        <div className="ai-approval-head">
                          <span className="ai-approval-icon">
                            <IconShieldGuard size={14} />
                          </span>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div className="ai-approval-title">
                              {isSaveRequest
                                ? t("ai.approval.saveTitle")
                                : t("ai.approval.permTitle", { tool: apr.tool_name })}
                            </div>
                            {apr.reason && <div className="ai-approval-reason">{apr.reason}</div>}
                          </div>
                        </div>
                        {apr.args_preview && (
                          <div className="ai-approval-args" title={apr.args_preview}>
                            {apr.args_preview}
                          </div>
                        )}
                        <div className="ai-approval-btns">
                          {isSaveRequest ? (
                            <>
                              <button
                                type="button"
                                className="ai-mini-btn"
                                onClick={() => void handleResolveApproval(apr, false)}
                              >
                                {t("ai.approval.later")}
                              </button>
                              <button
                                type="button"
                                className="ai-mini-btn primary"
                                onClick={() => {
                                  handleRequestMainWindowSave();
                                  void handleResolveApproval(apr, true);
                                }}
                              >
                                <IconSaveDisk size={12} />
                                <span>{t("ai.approval.saveInMain")}</span>
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                className="ai-mini-btn danger"
                                onClick={() => void handleResolveApproval(apr, false)}
                              >
                                {t("ai.approval.deny")}
                              </button>
                              <button
                                type="button"
                                className="ai-mini-btn primary"
                                onClick={() => void handleResolveApproval(apr, true)}
                              >
                                {t("ai.approval.allowOnce")}
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}

                  {errorBanner && (
                    <div className="ai-error-banner">
                      <IconAlertCircle size={13} />
                      <span style={{ flex: 1 }}>{errorBanner}</span>
                      <button
                        type="button"
                        className="ai-icon-btn"
                        aria-label={t("ai.error.dismissAria")}
                        onClick={() => setErrorBanner(null)}
                      >
                        <IconWinClose size={11} />
                      </button>
                    </div>
                  )}
                </div>

                {/* Live Studio Vocal Equalizer Working Banner */}
                {isRunning && (
                  <div className="ai-working-banner" role="status" aria-live="polite">
                    <div className="ai-working-left">
                      <span className="ai-eq-bars" aria-hidden="true">
                        <span />
                        <span />
                        <span />
                        <span />
                      </span>
                      <span className="ai-working-text">
                        {liveStatusLine || t("ai.status.processing")}
                      </span>
                    </div>
                    <span className="ai-working-timer">{formatElapsedTimer(elapsedSec)}</span>
                  </div>
                )}

                {/* Bottom Multi-line Composer */}
                <div className="ai-composer-wrap">
                  <div className={`ai-composer-box${isRunning ? " is-running" : ""}`}>
                    <textarea
                      ref={composerRef}
                      className="ai-composer-input"
                      rows={1}
                      placeholder={t("ai.composer.placeholder")}
                      value={draft}
                      onChange={(e) => {
                        setDraft(e.target.value);
                        e.target.style.height = "22px";
                        e.target.style.height = `${Math.min(112, e.target.scrollHeight)}px`;
                      }}
                      onKeyDown={(e) => {
                        e.stopPropagation();
                        if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                        if (e.key === "Enter" && !e.shiftKey) {
                          e.preventDefault();
                          void handleSend();
                        }
                      }}
                    />

                    {isRunning ? (
                      <button
                        type="button"
                        className="ai-send-btn is-stop"
                        aria-label={t("ai.composer.stopAria")}
                        data-tip={t("ai.composer.stopTip")}
                        onClick={() => void handleCancelTurn()}
                      >
                        <IconStop size={12} />
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="ai-send-btn"
                        aria-label={t("ai.composer.sendAria")}
                        data-tip={t("ai.composer.sendTip")}
                        disabled={!draft.trim()}
                        onClick={() => void handleSend()}
                      >
                        <IconSend size={13.5} />
                      </button>
                    )}
                  </div>

                  <div className="ai-composer-foot" ref={modelMenuRef}>
                    <div className="ai-composer-foot-left">
                      <button
                        type="button"
                        className={`ai-ctx-pill ${attachContext ? "active" : ""}`}
                        aria-pressed={attachContext}
                        data-tip={attachContext ? t("ai.context.onTip") : t("ai.context.offTip")}
                        onClick={() => setAttachContext((v) => !v)}
                      >
                        <IconContextLink size={11} />
                        <span>
                          {selCount > 0
                            ? t("ai.context.selectionPill", { count: selCount })
                            : contextHint?.active_slot_index !== null &&
                                contextHint?.active_slot_index !== undefined
                              ? t("ai.context.slotPill", {
                                  index: contextHint.active_slot_index + 1,
                                })
                              : t("ai.context.defaultPill")}
                        </span>
                      </button>

                      <button
                        type="button"
                        className={`ai-model-pill ${modelMenuOpen ? "open" : ""} ${
                          activeConfiguredModel ? "has-override" : ""
                        }`}
                        aria-label={t("ai.models.quickSwitchAria")}
                        aria-expanded={modelMenuOpen}
                        data-tip={t("ai.models.quickSwitchTip", {
                          driver: t(DRIVER_META[config.active_driver].labelKey),
                          model: activeEffectiveModel || t("ai.models.defaultLabel"),
                        })}
                        onClick={() => {
                          setDriverMenuOpen(false);
                          setModelMenuOpen((prev) => {
                            const next = !prev;
                            if (next) {
                              setCustomModelInput("");
                            }
                            return next;
                          });
                        }}
                      >
                        {modelSwitching || activeModelLoading ? (
                          <span className="ai-tool-spinner ai-model-pill-spin" />
                        ) : (
                          <IconModelChip size={11} />
                        )}
                        <span className="ai-model-pill-text">{compactModelLabel}</span>
                        <IconChevron size={10} collapsed={!modelMenuOpen} />
                      </button>
                    </div>

                    <span className="ai-hint-mono">
                      {isRunning ? liveStatusLine : t("ai.composer.enterHint")}
                    </span>

                    {modelMenuOpen && (
                      <div
                        className="ai-model-popover"
                        role="dialog"
                        aria-label={t("ai.models.switcherDialogAria")}
                      >
                        <div className="ai-model-pop-head">
                          <div className="ai-model-pop-head-left">
                            <span className="ai-model-pop-drv">
                              {DRIVER_META[config.active_driver].short}
                            </span>
                            <span className="ai-model-pop-src">
                              {activeModelLoading
                                ? t("ai.models.fetching")
                                : activeCatalog
                                  ? t(MODEL_SOURCE_LABEL_KEYS[activeCatalog.source])
                                  : t("ai.models.availableTitle")}
                            </span>
                          </div>
                          <button
                            type="button"
                            className="ai-icon-btn"
                            aria-label={t("ai.models.refreshAria")}
                            data-tip={t("ai.models.refreshTip")}
                            disabled={activeModelLoading}
                            onClick={() =>
                              void fetchModelsForDriver(config.active_driver, true)
                            }
                          >
                            <IconRefresh
                              size={12}
                              className={activeModelLoading ? "ai-spin-svg" : undefined}
                            />
                          </button>
                        </div>

                        {activeCatalog?.error && (
                          <div className="ai-model-pop-notice">
                            <IconAlertCircle size={11.5} />
                            <span>{activeCatalog.error}</span>
                          </div>
                        )}

                        <div className="ai-model-pop-list">
                          {activeModelLoading && activeCatalogModels.length === 0 ? (
                            <div className="ai-model-pop-empty">
                              <span className="ai-tool-spinner" />
                              <span>{t("ai.models.fetchingShort")}</span>
                            </div>
                          ) : (
                            <>
                              {config.active_driver !== "api" && (
                                <button
                                  type="button"
                                  className={`ai-model-item ${!activeConfiguredModel ? "active" : ""}`}
                                  disabled={modelSwitching}
                                  onClick={() =>
                                    void handleQuickModelSwitch(config.active_driver, "")
                                  }
                                >
                                  <div className="ai-model-item-main">
                                    <span className="ai-model-item-name">
                                      {t("ai.models.useDefault")}
                                    </span>
                                    {activeCatalog?.default_model && (
                                      <span className="ai-model-item-sub">
                                        {activeCatalog.default_model}
                                      </span>
                                    )}
                                  </div>
                                  <span className="ai-model-item-right">
                                    <span className="ai-model-tag">{t("ai.models.autoTag")}</span>
                                    {!activeConfiguredModel && (
                                      <span className="ai-model-check">
                                        <IconCheck size={11.5} />
                                      </span>
                                    )}
                                  </span>
                                </button>
                              )}

                              {activeConfiguredModel && !customOverrideInList && (
                                <button
                                  type="button"
                                  className="ai-model-item active"
                                  disabled={modelSwitching}
                                  onClick={() => setModelMenuOpen(false)}
                                >
                                  <div className="ai-model-item-main">
                                    <span className="ai-model-item-name">
                                      {activeConfiguredModel}
                                    </span>
                                    <span className="ai-model-item-sub">
                                      {t("ai.models.currentCustomSub")}
                                    </span>
                                  </div>
                                  <span className="ai-model-item-right">
                                    <span className="ai-model-check">
                                      <IconCheck size={11.5} />
                                    </span>
                                  </span>
                                </button>
                              )}

                              {activeCatalogModels.map((m) => {
                                const isSelected =
                                  activeConfiguredModel === m.id ||
                                  (!activeConfiguredModel &&
                                    config.active_driver === "api" &&
                                    activeEffectiveModel === m.id);
                                const showSubId = m.name !== m.id;
                                return (
                                  <button
                                    key={m.id}
                                    type="button"
                                    className={`ai-model-item ${isSelected ? "active" : ""}`}
                                    disabled={modelSwitching}
                                    title={m.description ? `${m.id} — ${m.description}` : m.id}
                                    onClick={() =>
                                      void handleQuickModelSwitch(config.active_driver, m.id)
                                    }
                                  >
                                    <div className="ai-model-item-main">
                                      <span className="ai-model-item-name">{m.name}</span>
                                      {(showSubId || m.description) && (
                                        <span className="ai-model-item-sub">
                                          {showSubId ? m.id : m.description}
                                        </span>
                                      )}
                                    </div>
                                    <span className="ai-model-item-right">
                                      {m.is_default && (
                                        <span className="ai-model-tag">
                                          {t("ai.models.defaultTag")}
                                        </span>
                                      )}
                                      {isSelected && (
                                        <span className="ai-model-check">
                                          <IconCheck size={11.5} />
                                        </span>
                                      )}
                                    </span>
                                  </button>
                                );
                              })}

                              {activeCatalogModels.length === 0 && !activeConfiguredModel && (
                                <div className="ai-model-pop-empty">
                                  <span>{t("ai.models.emptyPopover")}</span>
                                </div>
                              )}
                            </>
                          )}
                        </div>

                        <div className="ai-model-pop-custom">
                          <input
                            type="text"
                            className="ai-model-custom-input"
                            placeholder={t("ai.models.customPlaceholder")}
                            value={customModelInput}
                            onChange={(e) => setCustomModelInput(e.target.value)}
                            onKeyDown={(e) => {
                              e.stopPropagation();
                              if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                              if (e.key === "Enter") {
                                e.preventDefault();
                                if (customModelInput.trim()) {
                                  void handleQuickModelSwitch(
                                    config.active_driver,
                                    customModelInput
                                  );
                                }
                              } else if (e.key === "Escape") {
                                e.preventDefault();
                                setModelMenuOpen(false);
                              }
                            }}
                          />
                          <button
                            type="button"
                            className="ai-icon-btn active"
                            aria-label={t("ai.models.applyCustomAria")}
                            data-tip={t("ai.models.applyCustomTip")}
                            disabled={!customModelInput.trim() || modelSwitching}
                            onClick={() =>
                              void handleQuickModelSwitch(
                                config.active_driver,
                                customModelInput
                              )
                            }
                          >
                            <IconCheck size={12} />
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}
          </div>

          {/* Resize grips */}
          {embedded ? (
            <>
              <div className="ai-resize-e" onPointerDown={startEmbedResize("e")} />
              <div className="ai-resize-s" onPointerDown={startEmbedResize("s")} />
              <div
                className="ai-resize-se"
                aria-label={t("ai.resize.aria")}
                data-tip={t("ai.resize.tip")}
                onPointerDown={startEmbedResize("se")}
              >
                <IconCornerGrip />
              </div>
            </>
          ) : (
            <div
              className="ai-resize-se"
              aria-label={t("ai.resize.aria")}
              data-tip={t("ai.resize.tip")}
              onMouseDown={(e) => {
                if (e.button !== 0) return;
                e.preventDefault();
                void window.pywebview?.api?.start_resize?.("bottom-right");
              }}
            >
              <IconCornerGrip />
            </div>
          )}
        </>
      )}

      {/* Native 8-way resize edges (standalone mode) */}
      {!embedded &&
        resizeEdges.map((edge) => (
          <div
            key={edge}
            className={`win-resize-edge win-resize-${edge}`}
            data-resize-edge={edge}
            aria-hidden="true"
            onMouseDown={(e) => {
              if (e.button !== 0) return;
              e.preventDefault();
              void window.pywebview?.api?.start_resize?.(edge);
            }}
          />
        ))}

      {selectionCopyMenu && (
        <div
          className="ai-selection-copy-menu"
          style={{ left: selectionCopyMenu.x, top: selectionCopyMenu.y }}
          role="menu"
          aria-label={t("ai.selection.copyAria")}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="icon-btn"
            aria-label={t("ai.selection.copyAria")}
            data-tip={t("ai.selection.copyTip")}
            data-kbd="Ctrl+C"
            onClick={() => {
              const txt = selectionCopyMenu.text;
              setSelectionCopyMenu(null);
              void handleCopyText("selection", txt);
            }}
          >
            <IconClipboard size={13.5} />
          </button>
        </div>
      )}

      {!embedded && <StudioTooltip enabled={themeState.show_tooltips !== false} />}
    </div>
  );
};
