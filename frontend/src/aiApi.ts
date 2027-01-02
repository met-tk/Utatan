import { authHeaders, getSessionToken } from "./api";
import { getUiLanguage, t } from "./i18n";
import type {
  AiConfigState,
  AiConfigUpdatePayload,
  AiDriverId,
  AiEventEnvelope,
  AiMcpSnippetsResponse,
  AiModelCatalogResponse,
  AiModelOption,
  AiSessionDetail,
  AiSessionSummary,
  AiStatusResponse,
  AiTransactionRecord,
  AiUiCommand,
  LocalHarnessInfo,
  PendingApproval,
} from "./aiTypes";

async function extractAiError(res: Response): Promise<string> {
  const text = await res.text().catch(() => "");
  if (text) {
    try {
      const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown; error?: unknown };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail.trim();
      if (typeof parsed.message === "string" && parsed.message.trim()) return parsed.message.trim();
      if (typeof parsed.error === "string" && parsed.error.trim()) return parsed.error.trim();
    } catch {
      // Plain text error body
    }
    return text.slice(0, 240);
  }
  return t("api.requestFailed", { status: res.status });
}

async function handleAiJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(await extractAiError(res));
  }
  return (await res.json()) as T;
}

function normalizeDriverId(raw: unknown): AiDriverId {
  if (raw === "antigravity" || raw === "codex" || raw === "acp" || raw === "api") {
    return raw;
  }
  return "api";
}

function normalizeHarnesses(raw: unknown): Record<string, LocalHarnessInfo> {
  const out: Record<string, LocalHarnessInfo> = {};
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (item && typeof item === "object") {
        const rec = item as Record<string, unknown>;
        const id = String(rec.id ?? rec.name ?? "").trim();
        if (!id) continue;
        out[id] = {
          id,
          name: typeof rec.name === "string" ? rec.name : id,
          available: Boolean(rec.available ?? rec.ready),
          path: typeof rec.path === "string" ? rec.path : null,
          version: typeof rec.version === "string" ? rec.version : null,
          error: typeof rec.error === "string" ? rec.error : null,
        };
      }
    }
  } else if (raw && typeof raw === "object") {
    for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
      if (v && typeof v === "object") {
        const rec = v as Record<string, unknown>;
        out[k] = {
          id: typeof rec.id === "string" ? rec.id : k,
          name: typeof rec.name === "string" ? rec.name : k,
          available: Boolean(rec.available ?? rec.ready),
          path: typeof rec.path === "string" ? rec.path : null,
          version: typeof rec.version === "string" ? rec.version : null,
          error: typeof rec.error === "string" ? rec.error : null,
        };
      }
    }
  }
  return out;
}

export async function getAiStatusApi(refresh = false): Promise<AiStatusResponse> {
  const qs = refresh ? "?refresh=true" : "";
  const res = await fetch(`/api/ai/status${qs}`, {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<Record<string, unknown>>(res);
  const ws = (raw.workspace as Record<string, unknown> | undefined) ?? raw;
  return {
    ws_connected: Boolean(raw.ws_connected ?? ws.connected ?? raw.connected ?? false),
    project_id: typeof ws.project_id === "string" ? ws.project_id : null,
    project_name:
      typeof ws.project_name === "string" && ws.project_name.trim()
        ? ws.project_name
        : typeof raw.project_name === "string"
          ? raw.project_name
          : "",
    active_track_id: typeof ws.active_track_id === "string" ? ws.active_track_id : null,
    active_track_name:
      typeof ws.active_track_name === "string"
        ? ws.active_track_name
        : typeof raw.active_track_name === "string"
          ? raw.active_track_name
          : "",
    active_driver: normalizeDriverId(raw.active_driver ?? raw.driver),
    external_mcp_enabled: Boolean(raw.external_mcp_enabled ?? raw.mcp_enabled ?? true),
    read_only_mode: Boolean(raw.read_only_mode ?? raw.mcp_read_only ?? false),
    mcp_url: typeof raw.mcp_url === "string" ? raw.mcp_url : "",
    harnesses: normalizeHarnesses(raw.harnesses),
    theme: (raw.theme ?? ws.theme ?? null) as AiStatusResponse["theme"],
    selection: (raw.selection ?? ws.selection ?? null) as AiStatusResponse["selection"],
    running_session_id:
      typeof raw.running_session_id === "string" ? raw.running_session_id : null,
  };
}

function normalizeConfig(raw: Record<string, unknown>): AiConfigState {
  const apiObj = (raw.api as Record<string, unknown> | undefined) ?? {};
  const acpObj = (raw.acp as Record<string, unknown> | undefined) ?? {};
  const rawProto = apiObj.protocol ?? raw.api_protocol;
  const protocol =
    rawProto === "anthropic" || rawProto === "gemini" || rawProto === "openai_compat"
      ? rawProto
      : "openai_compat";

  return {
    active_driver: normalizeDriverId(raw.active_driver ?? raw.driver),
    api: {
      protocol,
      base_url: String(apiObj.base_url ?? raw.api_base_url ?? ""),
      model: String(apiObj.model ?? raw.api_model ?? ""),
      has_api_key: Boolean(apiObj.has_api_key ?? apiObj.has_key ?? raw.has_api_key ?? false),
      api_key_masked: String(apiObj.api_key_masked ?? apiObj.masked_key ?? raw.api_key_masked ?? ""),
      temperature:
        typeof apiObj.temperature === "number" ? apiObj.temperature : undefined,
      max_tokens:
        typeof apiObj.max_tokens === "number" ? apiObj.max_tokens : undefined,
    },
    antigravity_path: String(raw.antigravity_path ?? ""),
    antigravity_model: String(raw.antigravity_model ?? ""),
    codex_path: String(raw.codex_path ?? ""),
    codex_model: String(raw.codex_model ?? ""),
    acp: {
      command: String(acpObj.command ?? raw.acp_command ?? ""),
      args: Array.isArray(acpObj.args)
        ? acpObj.args.map((a) => String(a))
        : Array.isArray(raw.acp_args)
          ? (raw.acp_args as unknown[]).map((a) => String(a))
          : [],
    },
    acp_model: String(raw.acp_model ?? acpObj.model ?? ""),
    external_mcp_enabled: Boolean(raw.external_mcp_enabled ?? raw.mcp_enabled ?? true),
    read_only_mode: Boolean(raw.read_only_mode ?? raw.mcp_read_only ?? false),
  };
}

export async function getAiModelsApi(
  driver?: AiDriverId,
  refresh = false
): Promise<AiModelCatalogResponse> {
  const params = new URLSearchParams();
  if (driver) params.set("driver", driver);
  if (refresh) params.set("refresh", "true");
  const qs = params.toString();
  const res = await fetch(`/api/ai/models${qs ? `?${qs}` : ""}`, {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<Record<string, unknown>>(res);
  const rawModels = Array.isArray(raw.models) ? raw.models : [];
  const seen = new Set<string>();
  const models: AiModelOption[] = [];
  for (const item of rawModels) {
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    const id = String(rec.id ?? rec.model_id ?? rec.model ?? "").trim();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const name = String(rec.name ?? rec.display_name ?? id).trim() || id;
    const description =
      typeof rec.description === "string" && rec.description.trim()
        ? rec.description.trim()
        : undefined;
    models.push({
      id,
      name,
      description,
      is_default: Boolean(rec.is_default),
    });
  }
  const srcRaw = raw.source;
  const source: AiModelCatalogResponse["source"] =
    srcRaw === "live" || srcRaw === "config" || srcRaw === "fallback"
      ? srcRaw
      : "fallback";
  return {
    driver: normalizeDriverId(raw.driver ?? driver),
    current_model: String(raw.current_model ?? "").trim(),
    default_model: String(raw.default_model ?? "").trim(),
    models,
    source,
    error: typeof raw.error === "string" && raw.error.trim() ? raw.error.trim() : null,
  };
}

export async function getAiConfigApi(): Promise<AiConfigState> {
  const res = await fetch("/api/ai/config", {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<Record<string, unknown>>(res);
  const cfg = (raw.config as Record<string, unknown> | undefined) ?? raw;
  return normalizeConfig(cfg);
}

export async function updateAiConfigApi(
  payload: AiConfigUpdatePayload
): Promise<AiConfigState> {
  const res = await fetch("/api/ai/config", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  const raw = await handleAiJson<Record<string, unknown>>(res);
  const cfg = (raw.config as Record<string, unknown> | undefined) ?? raw;
  return normalizeConfig(cfg);
}

export async function getAiMcpSnippetApi(): Promise<AiMcpSnippetsResponse> {
  const res = await fetch("/api/ai/mcp/snippet", {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<Record<string, unknown>>(res);
  const sn = (raw.snippets as Record<string, unknown> | undefined) ?? raw;
  const stringifySnippet = (val: unknown): string => {
    if (typeof val === "string") return val;
    if (val && typeof val === "object") return JSON.stringify(val, null, 2);
    return "";
  };
  return {
    mcp_url: typeof raw.mcp_url === "string" ? raw.mcp_url : "",
    token_masked: typeof raw.token_masked === "string" ? raw.token_masked : undefined,
    stdio_command: typeof raw.stdio_command === "string" ? raw.stdio_command : undefined,
    snippets: {
      antigravity: stringifySnippet(sn.antigravity ?? sn.agy ?? sn.http),
      codex: stringifySnippet(sn.codex ?? sn.codex_toml ?? sn.stdio),
      generic: stringifySnippet(sn.generic ?? sn.mcp_json ?? sn.http),
    },
  };
}

export async function listAiSessionsApi(): Promise<AiSessionSummary[]> {
  const res = await fetch("/api/ai/sessions", {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<{ sessions?: AiSessionSummary[] } | AiSessionSummary[]>(res);
  if (Array.isArray(raw)) return raw;
  return Array.isArray(raw.sessions) ? raw.sessions : [];
}

export async function createAiSessionApi(opts?: {
  title?: string;
  driver?: AiDriverId;
}): Promise<AiSessionDetail> {
  const res = await fetch("/api/ai/sessions", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(opts ?? {}),
  });
  const raw = await handleAiJson<{ session?: AiSessionDetail } & Partial<AiSessionDetail>>(res);
  const s = (raw.session ?? raw) as AiSessionDetail;
  return {
    ...s,
    messages: Array.isArray(s.messages) ? s.messages : [],
    pending_approvals: Array.isArray(s.pending_approvals) ? s.pending_approvals : [],
  };
}

export async function getAiSessionApi(sessionId: string): Promise<AiSessionDetail> {
  const res = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}`, {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<{ session?: AiSessionDetail } & Partial<AiSessionDetail>>(res);
  const s = (raw.session ?? raw) as AiSessionDetail;
  return {
    ...s,
    messages: Array.isArray(s.messages) ? s.messages : [],
    pending_approvals: Array.isArray(s.pending_approvals) ? s.pending_approvals : [],
  };
}

export async function deleteAiSessionApi(sessionId: string): Promise<{ deleted: boolean }> {
  const res = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: await authHeaders(),
  });
  return handleAiJson<{ deleted: boolean }>(res);
}

export async function sendAiMessageApi(
  sessionId: string,
  payload: {
    content: string;
    driver?: AiDriverId;
    include_selection_context?: boolean;
    context_note?: string;
  }
): Promise<{ turn_id?: string; message_id?: string; accepted?: boolean }> {
  const res = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  return handleAiJson(res);
}

export async function cancelAiTurnApi(sessionId: string): Promise<{ cancelled: boolean }> {
  const res = await fetch(`/api/ai/sessions/${encodeURIComponent(sessionId)}/cancel`, {
    method: "POST",
    headers: await authHeaders(),
  });
  return handleAiJson(res);
}

export async function resolveAiApprovalApi(
  sessionId: string,
  approvalId: string,
  approved: boolean
): Promise<{ resolved: boolean; approval?: PendingApproval }> {
  const res = await fetch(
    `/api/ai/sessions/${encodeURIComponent(sessionId)}/approvals/${encodeURIComponent(approvalId)}`,
    {
      method: "POST",
      headers: await authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ approved }),
    }
  );
  return handleAiJson(res);
}

export async function listAiTransactionsApi(): Promise<AiTransactionRecord[]> {
  const res = await fetch("/api/ai/transactions", {
    method: "GET",
    headers: await authHeaders(),
  });
  const raw = await handleAiJson<{ transactions?: AiTransactionRecord[] } | AiTransactionRecord[]>(
    res
  );
  if (Array.isArray(raw)) return raw;
  return Array.isArray(raw.transactions) ? raw.transactions : [];
}

export async function revertAiTransactionApi(
  txId: string,
  mode: "single" | "checkpoint" = "single"
): Promise<{
  ok?: boolean;
  reverted?: boolean;
  tx_id?: string;
  reverted_tx_ids?: string[];
  transactions?: AiTransactionRecord[];
  error?: string;
  requires_checkpoint?: boolean;
}> {
  const res = await fetch(`/api/ai/transactions/${encodeURIComponent(txId)}/revert`, {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ mode }),
  });
  return handleAiJson(res);
}

export async function redoAiTransactionApi(txId: string): Promise<{
  ok?: boolean;
  restored?: boolean;
  tx_id?: string;
  transactions?: AiTransactionRecord[];
}> {
  const res = await fetch(`/api/ai/transactions/${encodeURIComponent(txId)}/redo`, {
    method: "POST",
    headers: await authHeaders(),
  });
  return handleAiJson(res);
}

export async function dispatchAiUiCommandApi(
  cmd: AiUiCommand
): Promise<{ dispatched?: boolean; ok?: boolean }> {
  const res = await fetch("/api/ai/ui-command", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(cmd),
  });
  return handleAiJson(res);
}

export async function buildAiWsUrl(): Promise<string> {
  const token = await getSessionToken();
  const lang = getUiLanguage();
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.host;
  const params = new URLSearchParams();
  if (token) params.set("token", token);
  params.set("lang", lang);
  return `${proto}//${host}/api/ai/ws?${params.toString()}`;
}

/**
 * Authenticated Fetch-based SSE subscription with automatic exponential backoff reconnect.
 * Uses X-Utatan-Token header so session tokens never leak into EventSource URLs.
 */
export function subscribeAiEvents(opts: {
  sessionId?: string | null;
  onEvent: (ev: AiEventEnvelope) => void;
  onConnectionChange?: (connected: boolean) => void;
}): () => void {
  let disposed = false;
  let activeCtrl: AbortController | null = null;
  let retryTimer: number | null = null;
  let backoffMs = 600;

  const scheduleRetry = () => {
    if (disposed) return;
    opts.onConnectionChange?.(false);
    const delay = backoffMs;
    backoffMs = Math.min(5000, Math.round(backoffMs * 1.6));
    retryTimer = window.setTimeout(() => {
      retryTimer = null;
      void connect();
    }, delay);
  };

  const connect = async () => {
    if (disposed) return;
    activeCtrl = new AbortController();
    try {
      const qs = opts.sessionId
        ? `?session_id=${encodeURIComponent(opts.sessionId)}`
        : "";
      const res = await fetch(`/api/ai/events${qs}`, {
        method: "GET",
        headers: await authHeaders({ Accept: "text/event-stream" }),
        signal: activeCtrl.signal,
      });
      if (!res.ok || !res.body) {
        scheduleRetry();
        return;
      }
      backoffMs = 600;
      opts.onConnectionChange?.(true);

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let currentEventType = "";
      let dataLines: string[] = [];

      const flushFrame = () => {
        if (dataLines.length === 0) {
          currentEventType = "";
          return;
        }
        const rawData = dataLines.join("\n").trim();
        dataLines = [];
        const fallbackType = currentEventType;
        currentEventType = "";
        if (!rawData || rawData === "[DONE]") return;
        try {
          const parsed = JSON.parse(rawData) as Partial<AiEventEnvelope> & Record<string, unknown>;
          const evType =
            typeof parsed.type === "string" && parsed.type
              ? parsed.type
              : fallbackType || "message";
          opts.onEvent({
            type: evType,
            session_id: typeof parsed.session_id === "string" ? parsed.session_id : null,
            turn_id: typeof parsed.turn_id === "string" ? parsed.turn_id : null,
            payload:
              parsed.payload && typeof parsed.payload === "object"
                ? (parsed.payload as Record<string, unknown>)
                : (parsed as Record<string, unknown>),
            timestamp: parsed.timestamp ?? Date.now(),
          });
        } catch {
          // Ignore malformed keepalive frames
        }
      };

      while (!disposed) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (line === "") {
            flushFrame();
          } else if (line.startsWith(":")) {
            // SSE comment/heartbeat
          } else if (line.startsWith("event:")) {
            currentEventType = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trimStart());
          }
        }
      }
    } catch {
      // Aborted or network disconnect
    } finally {
      activeCtrl = null;
      if (!disposed) {
        scheduleRetry();
      }
    }
  };

  void connect();

  return () => {
    disposed = true;
    if (retryTimer !== null) {
      window.clearTimeout(retryTimer);
      retryTimer = null;
    }
    if (activeCtrl) {
      activeCtrl.abort();
      activeCtrl = null;
    }
  };
}
