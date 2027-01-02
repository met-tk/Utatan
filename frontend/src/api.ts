import { UI_LANGUAGE_META, getUiLanguage, t, type UiLanguage } from "./i18n";
import type {
  AudioComputeStatus,
  BuiltinSingerStatus,
  EngineType,
  ExpressionCurvesResponse,
  ExtendedFormatInfo,
  InstalledDiffSingerBank,
  KanaProject,
  LoadedVoicebankInfo,
  LyricLanguage,
  NoteItem,
  NotepadPage,
  PhraseSlot,
  RenderDeviceMode,
  SectionItem,
  StickyNotePrefs,
  StructuredAlignmentReport,
  StudioSettings,
  TempoPoint,
  ThemePresetId,
  TrackParams,
  UpdateState,
  VocalRulesConfig,
  VoicebankCatalogState,
} from "./types";

export interface NotepadWindowOpenOpts {
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  collapsed?: boolean;
  translucent?: boolean;
  onTop?: boolean;
  backgroundColor?: string;
}

export interface NotepadWindowBounds {
  x: number;
  y: number;
  width: number;
  height: number;
  visible_height: number;
  on_top: boolean;
  collapsed: boolean;
}

export type AiWindowOpenOpts = NotepadWindowOpenOpts;
export type AiWindowBounds = NotepadWindowBounds;

export interface NotepadSyncState {
  project_id: string;
  project_name: string;
  pages: NotepadPage[];
  active_page_id: string;
  theme: ThemePresetId | string;
  accent: string;
  accent_soft: string;
  accent_glow: string;
  is_light: boolean;
  show_tooltips: boolean;
  ui_language?: UiLanguage;
  sticky_prefs?: StickyNotePrefs | null;
  load_epoch: number;
  revision: number;
}

export interface PyWebViewApi {
  get_session_token?: () => Promise<string>;
  set_ui_language?: (lang: string) => Promise<boolean>;
  minimize_window?: () => Promise<void>;
  toggle_maximize?: () => Promise<boolean>;
  close_window?: () => Promise<boolean | void>;
  start_drag?: () => Promise<boolean>;
  start_resize?: (edge: string) => Promise<boolean>;
  is_maximized?: () => Promise<boolean>;
  pick_open_file?: () => Promise<string | null>;
  pick_save_file?: (defaultName: string, ext: string) => Promise<string | null>;
  pick_voicebank_dir?: () => Promise<string | null>;
  pick_diffsinger_archive?: () => Promise<string | null>;
  open_notepad_window?: (opts?: NotepadWindowOpenOpts) => Promise<boolean>;
  close_notepad_window?: () => Promise<boolean>;
  toggle_notepad_window?: (opts?: NotepadWindowOpenOpts) => Promise<boolean>;
  is_notepad_open?: () => Promise<boolean>;
  open_ai_window?: (opts?: AiWindowOpenOpts) => Promise<boolean>;
  close_ai_window?: () => Promise<boolean>;
  toggle_ai_window?: (opts?: AiWindowOpenOpts) => Promise<boolean>;
  is_ai_open?: () => Promise<boolean>;
  set_on_top?: (enabled: boolean) => Promise<boolean>;
  set_opacity?: (opacity: number) => Promise<boolean>;
  set_collapsed?: (collapsed: boolean, expandedHeight?: number) => Promise<boolean>;
  get_bounds?: () => Promise<NotepadWindowBounds | null>;
}

declare global {
  interface Window {
    pywebview?: {
      api?: PyWebViewApi;
    };
  }
}

let cachedToken: string | null = null;

export async function getSessionToken(): Promise<string> {
  if (cachedToken) return cachedToken;
  if (window.pywebview?.api?.get_session_token) {
    try {
      const t = await window.pywebview.api.get_session_token();
      if (t) {
        cachedToken = t;
        return t;
      }
    } catch {
      // Fallback to meta tag
    }
  }
  const meta = document.querySelector('meta[name="utatan-token"]');
  const content = meta?.getAttribute("content") ?? "";
  if (content && content !== "__UTATAN_SESSION_TOKEN__") {
    cachedToken = content;
    return content;
  }
  return "";
}

export async function authHeaders(extra?: Record<string, string>): Promise<Record<string, string>> {
  const token = await getSessionToken();
  const lang = getUiLanguage();
  return {
    "X-Utatan-Lang": lang,
    "Accept-Language": UI_LANGUAGE_META[lang].htmlLang,
    ...(token ? { "X-Utatan-Token": token } : {}),
    ...(extra ?? {}),
  };
}

export function isDesktopShell(): boolean {
  return Boolean(window.pywebview?.api?.pick_open_file);
}

export function hasNativeNotepadWindow(): boolean {
  return Boolean(window.pywebview?.api?.toggle_notepad_window);
}

export function hasNativeAiWindow(): boolean {
  return Boolean(window.pywebview?.api?.toggle_ai_window);
}

export function isStandaloneNotepadShell(): boolean {
  return Boolean(window.pywebview?.api?.set_on_top);
}

export function isStandaloneAiShell(): boolean {
  return Boolean(window.pywebview?.api?.set_on_top);
}

export function hasNativeWindowDrag(): boolean {
  return typeof window.pywebview?.api?.start_drag === "function";
}

async function extractErrorMessage(res: Response): Promise<string> {
  const text = await res.text().catch(() => "");
  if (text) {
    try {
      const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail.trim();
      if (typeof parsed.message === "string" && parsed.message.trim()) return parsed.message.trim();
    } catch {
      // Plain text error body
    }
    return text.slice(0, 220);
  }
  return t("api.requestFailed", { status: res.status });
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res));
  }
  return (await res.json()) as T;
}

export async function fetchFormatsApi(): Promise<{
  formats: Array<{
    engine: string;
    plugin: string;
    ext: string;
    tag: string;
    available: boolean;
    in_place_patch: boolean;
  }>;
  extended_formats: ExtendedFormatInfo[];
  open_extensions: string[];
}> {
  const res = await fetch("/api/formats", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson(res);
}

export async function createNewProjectApi(): Promise<KanaProject> {
  const res = await fetch("/api/project/new", {
    method: "POST",
    headers: await authHeaders(),
  });
  return handleJson<KanaProject>(res);
}

export async function importProjectFile(file: File): Promise<KanaProject> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/project/import", {
    method: "POST",
    headers: await authHeaders(),
    body: fd,
  });
  return handleJson<KanaProject>(res);
}

export async function openProjectByPath(filePath: string): Promise<KanaProject> {
  const res = await fetch("/api/project/open-path", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ file_path: filePath }),
  });
  return handleJson<KanaProject>(res);
}

export async function detectStructureApi(params: {
  notes: NoteItem[];
  phrase_gap_ticks?: number;
  section_gap_ticks?: number;
  preserve_lyrics?: boolean;
}): Promise<{ sections: SectionItem[]; slots: PhraseSlot[] }> {
  const res = await fetch("/api/structure/detect", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  return handleJson(res);
}

export async function alignSlotsApi(params: {
  notes: NoteItem[];
  sections: SectionItem[];
  slots: PhraseSlot[];
  rules: VocalRulesConfig;
}): Promise<StructuredAlignmentReport> {
  const res = await fetch("/api/lyrics/align-slots", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  return handleJson<StructuredAlignmentReport>(res);
}

export async function bulkFillSlotsApi(params: {
  notes: NoteItem[];
  sections: SectionItem[];
  slots: PhraseSlot[];
  bulk_text: string;
  rules: VocalRulesConfig;
}): Promise<StructuredAlignmentReport> {
  const res = await fetch("/api/lyrics/bulk-fill-slots", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  return handleJson<StructuredAlignmentReport>(res);
}

export async function buildClipboardApi(
  notes: NoteItem[],
  engine: EngineType
): Promise<string> {
  const res = await fetch("/api/lyrics/clipboard", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ notes, engine, separator: " " }),
  });
  const data = await handleJson<{ text: string }>(res);
  return data.text;
}

export async function exportProjectApi(
  project: KanaProject,
  targetEngine: EngineType,
  outputPath?: string,
  targetPlugin?: string
): Promise<{ blob?: Blob; filename: string; savedPath?: string }> {
  const res = await fetch("/api/project/export", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project,
      target_engine: targetEngine,
      target_plugin: targetPlugin ?? null,
      output_path: outputPath ?? null,
    }),
  });
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res));
  }
  if (outputPath) {
    const json = (await res.json()) as { saved: boolean; path: string };
    return { filename: outputPath, savedPath: json.path };
  }
  const encoded = res.headers.get("X-Utatan-Filename");
  const filename = encoded ? decodeURIComponent(encoded) : `${project.name}.${targetPlugin || targetEngine}`;
  const blob = await res.blob();
  return { blob, filename };
}

export async function saveInPlaceApi(
  project: KanaProject,
  trackIndex: number,
  syncGeometry = true,
  patchAllTracks = true
): Promise<{ patched: boolean; path: string; backup_path: string | null; patched_tracks?: number }> {
  const res = await fetch("/api/project/save-in-place", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project,
      track_index: trackIndex,
      sync_geometry: syncGeometry,
      create_backup: true,
      patch_all_tracks: patchAllTracks,
    }),
  });
  return handleJson(res);
}

export async function saveUtatanApi(
  project: KanaProject,
  outputPath?: string
): Promise<{ blob?: Blob; filename: string; savedPath?: string }> {
  const res = await fetch("/api/project/save-utatan", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project,
      output_path: outputPath ?? null,
    }),
  });
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res));
  }
  if (outputPath) {
    const json = (await res.json()) as { saved: boolean; path: string };
    return { filename: outputPath, savedPath: json.path };
  }
  const encoded = res.headers.get("X-Utatan-Filename");
  const filename = encoded ? decodeURIComponent(encoded) : `${project.name || "Untitled"}.utatan`;
  const blob = await res.blob();
  return { blob, filename };
}

export async function saveKrollApi(project: KanaProject): Promise<Blob> {
  const res = await fetch("/api/project/save-draft", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(project),
  });
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res));
  }
  return res.blob();
}

export async function getAutosaveApi(): Promise<{
  has_autosave: boolean;
  project: KanaProject | null;
  updated_at?: number;
}> {
  const res = await fetch("/api/session/autosave", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson(res);
}

export async function saveAutosaveApi(project: KanaProject): Promise<{ saved: boolean; bytes?: number }> {
  const res = await fetch("/api/session/autosave", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(project),
  });
  return handleJson(res);
}

export async function clearAutosaveApi(): Promise<{ cleared: boolean }> {
  const res = await fetch("/api/session/autosave", {
    method: "DELETE",
    headers: await authHeaders(),
  });
  return handleJson(res);
}

export async function getPreferencesApi(): Promise<{
  has_preferences: boolean;
  preferences: Record<string, unknown>;
}> {
  const res = await fetch("/api/preferences", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson(res);
}

export async function savePreferencesApi(
  preferences: StudioSettings
): Promise<{ saved: boolean; bytes?: number }> {
  const res = await fetch("/api/preferences", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ preferences }),
  });
  return handleJson(res);
}

export async function getNotepadSyncStateApi(): Promise<{
  has_state: boolean;
  state: NotepadSyncState | null;
}> {
  const res = await fetch("/api/notepad/state", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson(res);
}

export async function saveNotepadSyncStateApi(
  state: NotepadSyncState
): Promise<{ saved: boolean; revision: number; load_epoch?: number; stale?: boolean }> {
  const res = await fetch("/api/notepad/state", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(state),
  });
  return handleJson(res);
}

export async function saveProjectCompanionNotepadApi(
  params: {
    source_path: string;
    pages: NotepadPage[];
    active_page_id: string;
  },
  opts?: { keepalive?: boolean }
): Promise<{ saved: boolean; reason?: string }> {
  const body = JSON.stringify(params);
  const useKeepalive = Boolean(opts?.keepalive && new TextEncoder().encode(body).byteLength <= 60 * 1024);
  const res = await fetch("/api/notepad/project-save", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body,
    keepalive: useKeepalive,
  });
  return handleJson(res);
}

export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1500);
}

export async function loadUtauVoicebankApi(dirPath: string): Promise<LoadedVoicebankInfo> {
  const res = await fetch("/api/voicebank/utau/load", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ dir_path: dirPath }),
  });
  return handleJson<LoadedVoicebankInfo>(res);
}

export async function renderUtauWavApi(
  params: {
    voicebank_id: string;
    notes: NoteItem[];
    tempos: TempoPoint[];
    ticks_per_beat: number;
  },
  signal?: AbortSignal
): Promise<ArrayBuffer> {
  const res = await fetch("/api/voicebank/utau/render", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
    signal,
  });
  if (!res.ok) throw new Error(await extractErrorMessage(res));
  return res.arrayBuffer();
}

export async function getBuiltinSingerStatusApi(): Promise<BuiltinSingerStatus> {
  const res = await fetch("/api/voicebank/builtin/status", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson<BuiltinSingerStatus>(res);
}

export async function renderBuiltinSingerWavApi(
  params: {
    singer_id: number;
    notes: NoteItem[];
    tempos: TempoPoint[];
    ticks_per_beat: number;
    params?: TrackParams | null;
  },
  signal?: AbortSignal
): Promise<ArrayBuffer> {
  const body: Record<string, unknown> = {
    singer_id: params.singer_id,
    notes: params.notes,
    tempos: params.tempos,
    ticks_per_beat: params.ticks_per_beat,
  };
  if (params.params) {
    body.params = params.params;
  }
  const res = await fetch("/api/voicebank/builtin/render", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) throw new Error(await extractErrorMessage(res));
  return res.arrayBuffer();
}

export async function getUpdateStatusApi(): Promise<UpdateState> {
  const res = await fetch("/api/update/status", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson<UpdateState>(res);
}

export async function checkUpdatesApi(useMirrors: boolean): Promise<UpdateState> {
  const res = await fetch("/api/update/check", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ use_mirrors: useMirrors }),
  });
  return handleJson<UpdateState>(res);
}

export async function downloadUpdateApi(useMirrors: boolean): Promise<UpdateState> {
  const res = await fetch("/api/update/download", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ use_mirrors: useMirrors }),
  });
  return handleJson<UpdateState>(res);
}

export async function cancelUpdateApi(): Promise<UpdateState> {
  const res = await fetch("/api/update/cancel", {
    method: "POST",
    headers: await authHeaders(),
  });
  return handleJson<UpdateState>(res);
}

export async function openUpdateReleaseApi(): Promise<{ url: string }> {
  const res = await fetch("/api/update/open-release", {
    method: "POST",
    headers: await authHeaders(),
  });
  return handleJson<{ url: string }>(res);
}

export interface ImportLocalDiffSingerResponse {
  imported?: InstalledDiffSingerBank;
  bank?: InstalledDiffSingerBank;
  installed_bank?: InstalledDiffSingerBank;
  catalog?: VoicebankCatalogState;
  state?: VoicebankCatalogState;
}

export async function getVoicebankCatalogApi(): Promise<VoicebankCatalogState> {
  const res = await fetch("/api/voicebank/catalog", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson<VoicebankCatalogState>(res);
}

export async function refreshVoicebankCatalogApi(
  useMirrors = false
): Promise<VoicebankCatalogState> {
  const res = await fetch("/api/voicebank/catalog/refresh", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ use_mirrors: useMirrors }),
  });
  return handleJson<VoicebankCatalogState>(res);
}

export async function downloadVoicebanksApi(
  bankIds: string[],
  useMirrors = true
): Promise<VoicebankCatalogState> {
  const res = await fetch("/api/voicebank/download", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ bank_ids: bankIds, use_mirrors: useMirrors }),
  });
  return handleJson<VoicebankCatalogState>(res);
}

export async function cancelVoicebankDownloadApi(
  bankId?: string | null
): Promise<VoicebankCatalogState> {
  const res = await fetch("/api/voicebank/download/cancel", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ bank_id: bankId ?? null }),
  });
  return handleJson<VoicebankCatalogState>(res);
}

export async function uninstallVoicebankApi(
  bankId: string
): Promise<ImportLocalDiffSingerResponse & Partial<VoicebankCatalogState>> {
  const res = await fetch(`/api/voicebank/${encodeURIComponent(bankId)}`, {
    method: "DELETE",
    headers: await authHeaders(),
  });
  return handleJson<ImportLocalDiffSingerResponse & Partial<VoicebankCatalogState>>(res);
}

export async function importLocalDiffSingerApi(
  path: string
): Promise<ImportLocalDiffSingerResponse & Partial<VoicebankCatalogState>> {
  const res = await fetch("/api/voicebank/diffsinger/import-local", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ path }),
  });
  return handleJson<ImportLocalDiffSingerResponse & Partial<VoicebankCatalogState>>(res);
}

export interface RenderedWavWithMeta {
  wav: ArrayBuffer;
  leadInSec: number;
}

export async function renderDiffSingerWavWithMetaApi(
  params: {
    bank_id: string;
    speaker?: string | null;
    language: LyricLanguage;
    notes: NoteItem[];
    tempos: TempoPoint[];
    ticks_per_beat: number;
    fast_preview?: boolean;
    params?: TrackParams | null;
  },
  signal?: AbortSignal
): Promise<RenderedWavWithMeta> {
  const body: Record<string, unknown> = {
    bank_id: params.bank_id,
    speaker: params.speaker ?? null,
    language: params.language,
    notes: params.notes,
    tempos: params.tempos,
    ticks_per_beat: params.ticks_per_beat,
    fast_preview: Boolean(params.fast_preview),
  };
  if (params.params) {
    body.params = params.params;
  }
  const res = await fetch("/api/voicebank/diffsinger/render", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) throw new Error(await extractErrorMessage(res));
  const rawLead = Number(res.headers.get("X-Utatan-Lead-In-Sec"));
  const leadInSec = Number.isFinite(rawLead) && rawLead >= 0 && rawLead < 2.0 ? rawLead : 0;
  return { wav: await res.arrayBuffer(), leadInSec };
}

export async function renderDiffSingerWavApi(
  params: {
    bank_id: string;
    speaker?: string | null;
    language: LyricLanguage;
    notes: NoteItem[];
    tempos: TempoPoint[];
    ticks_per_beat: number;
    fast_preview?: boolean;
    params?: TrackParams | null;
  },
  signal?: AbortSignal
): Promise<ArrayBuffer> {
  const res = await renderDiffSingerWavWithMetaApi(params, signal);
  return res.wav;
}

export interface ExpressionCurvesRequestParams {
  engine: "diffsinger" | "voicevox";
  bank_id?: string | null;
  speaker?: string | null;
  singer_id?: number | null;
  language?: LyricLanguage;
  notes: NoteItem[];
  tempos: TempoPoint[];
  ticks_per_beat: number;
  params?: TrackParams | null;
}

export async function fetchExpressionCurvesApi(
  req: ExpressionCurvesRequestParams,
  signal?: AbortSignal
): Promise<ExpressionCurvesResponse> {
  const body: Record<string, unknown> = {
    engine: req.engine,
    bank_id: req.bank_id ?? null,
    speaker: req.speaker ?? null,
    singer_id: req.singer_id ?? null,
    language: req.language ?? "ja",
    notes: req.notes,
    tempos: req.tempos,
    ticks_per_beat: req.ticks_per_beat,
  };
  if (req.params) {
    body.params = req.params;
  }
  const res = await fetch("/api/audio/expression-curves", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
    signal,
  });
  return handleJson<ExpressionCurvesResponse>(res);
}

export interface AiRetakeRequestParams {
  bank_id: string;
  speaker?: string | null;
  language?: LyricLanguage;
  notes: NoteItem[];
  tempos: TempoPoint[];
  ticks_per_beat: number;
  params?: TrackParams | null;
  start_tick: number;
  end_tick: number;
  target: "pitch" | "variance" | "both";
  seed: number;
}

export async function triggerAiRetakeApi(
  req: AiRetakeRequestParams,
  signal?: AbortSignal
): Promise<ExpressionCurvesResponse> {
  const body: Record<string, unknown> = {
    bank_id: req.bank_id,
    speaker: req.speaker ?? null,
    language: req.language ?? "ja",
    notes: req.notes,
    tempos: req.tempos,
    ticks_per_beat: req.ticks_per_beat,
    start_tick: Math.max(0, Math.round(req.start_tick)),
    end_tick: Math.max(0, Math.round(req.end_tick)),
    target: req.target,
    seed: Math.max(1, Math.round(req.seed)),
  };
  if (req.params) {
    body.params = req.params;
  }
  const res = await fetch("/api/audio/ai-retake", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
    signal,
  });
  return handleJson<ExpressionCurvesResponse>(res);
}

export async function getAudioComputeStatusApi(): Promise<AudioComputeStatus> {
  const res = await fetch("/api/audio/compute", {
    headers: await authHeaders(),
  });
  return handleJson<AudioComputeStatus>(res);
}

export async function updateAudioComputeApi(req: {
  mode?: RenderDeviceMode;
  cpu_threads?: number;
}): Promise<AudioComputeStatus> {
  const res = await fetch("/api/audio/compute", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(req),
  });
  return handleJson<AudioComputeStatus>(res);
}

const MAX_AUTH_IMAGE_CACHE = 24;
const authImageBlobCache = new Map<string, string>();

export function invalidateAuthorizedImageBlobUrl(url: string): void {
  const key = (url || "").trim();
  if (!key) return;
  const cached = authImageBlobCache.get(key);
  if (cached) {
    authImageBlobCache.delete(key);
    try {
      URL.revokeObjectURL(cached);
    } catch {
      // ignore revoke errors
    }
  }
}

export async function fetchAuthorizedImageBlobUrl(
  url: string,
  signal?: AbortSignal
): Promise<string | null> {
  const key = (url || "").trim();
  if (!key) return null;
  try {
    const parsed = new URL(key, window.location.origin);
    if (parsed.origin !== window.location.origin || !parsed.pathname.startsWith("/api/")) {
      return null;
    }
  } catch {
    return null;
  }

  const cached = authImageBlobCache.get(key);
  if (cached) {
    authImageBlobCache.delete(key);
    authImageBlobCache.set(key, cached);
    return cached;
  }

  if (signal?.aborted) return null;

  try {
    const res = await fetch(key, {
      method: "GET",
      headers: await authHeaders(),
      signal,
    });
    if (!res.ok) {
      return null;
    }
    const contentType = (res.headers.get("content-type") || "").toLowerCase();
    const blob = await res.blob();
    if (signal?.aborted || !blob || blob.size === 0) {
      return null;
    }
    const effectiveType = (blob.type || contentType).toLowerCase();
    if (!effectiveType || !effectiveType.startsWith("image/") || effectiveType.includes("svg")) {
      return null;
    }
    const existing = authImageBlobCache.get(key);
    if (existing) {
      authImageBlobCache.delete(key);
      authImageBlobCache.set(key, existing);
      return existing;
    }
    const objectUrl = URL.createObjectURL(blob);
    authImageBlobCache.set(key, objectUrl);
    while (authImageBlobCache.size > MAX_AUTH_IMAGE_CACHE) {
      const oldestKey = authImageBlobCache.keys().next().value;
      if (oldestKey === undefined) break;
      const oldestUrl = authImageBlobCache.get(oldestKey);
      authImageBlobCache.delete(oldestKey);
      if (oldestUrl) {
        URL.revokeObjectURL(oldestUrl);
      }
    }
    return objectUrl;
  } catch {
    return null;
  }
}
