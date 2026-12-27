import type {
  BuiltinSingerStatus,
  EngineType,
  KanaProject,
  LoadedVoicebankInfo,
  NoteItem,
  PhraseSlot,
  SectionItem,
  StructuredAlignmentReport,
  TempoPoint,
  UpdateState,
  VocalRulesConfig,
} from "./types";

declare global {
  interface Window {
    pywebview?: {
      api?: {
        get_session_token?: () => Promise<string>;
        minimize_window?: () => Promise<void>;
        toggle_maximize?: () => Promise<boolean>;
        close_window?: () => Promise<void>;
        pick_open_file?: () => Promise<string | null>;
        pick_save_file?: (defaultName: string, ext: string) => Promise<string | null>;
        pick_voicebank_dir?: () => Promise<string | null>;
      };
    };
  }
}

let cachedToken: string | null = null;

async function getSessionToken(): Promise<string> {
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
  const meta = document.querySelector('meta[name="kanaroll-token"]');
  const content = meta?.getAttribute("content") ?? "";
  if (content && content !== "__KANAROLL_SESSION_TOKEN__") {
    cachedToken = content;
    return content;
  }
  return "";
}

async function authHeaders(extra?: Record<string, string>): Promise<Record<string, string>> {
  const token = await getSessionToken();
  return {
    ...(token ? { "X-KanaRoll-Token": token } : {}),
    ...(extra ?? {}),
  };
}

export function isDesktopShell(): boolean {
  return Boolean(window.pywebview?.api?.pick_open_file);
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function fetchDemoProject(): Promise<KanaProject> {
  const res = await fetch("/api/project/demo", {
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
  outputPath?: string
): Promise<{ blob?: Blob; filename: string; savedPath?: string }> {
  const res = await fetch("/api/project/export", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project,
      target_engine: targetEngine,
      output_path: outputPath ?? null,
    }),
  });
  if (!res.ok) {
    throw new Error(await res.text());
  }
  if (outputPath) {
    const json = (await res.json()) as { saved: boolean; path: string };
    return { filename: outputPath, savedPath: json.path };
  }
  const encoded = res.headers.get("X-KanaRoll-Filename");
  const filename = encoded ? decodeURIComponent(encoded) : `${project.name}.${targetEngine}`;
  const blob = await res.blob();
  return { blob, filename };
}

export async function saveInPlaceApi(
  project: KanaProject,
  trackIndex: number,
  syncGeometry = true
): Promise<{ patched: boolean; path: string; backup_path: string | null }> {
  const res = await fetch("/api/project/save-in-place", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project,
      track_index: trackIndex,
      sync_geometry: syncGeometry,
      create_backup: true,
    }),
  });
  return handleJson(res);
}

export async function saveKrollApi(project: KanaProject): Promise<Blob> {
  const res = await fetch("/api/project/save-kroll", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(project),
  });
  if (!res.ok) {
    throw new Error(await res.text());
  }
  return res.blob();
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

export async function renderUtauWavApi(params: {
  voicebank_id: string;
  notes: NoteItem[];
  tempos: TempoPoint[];
  ticks_per_beat: number;
}): Promise<ArrayBuffer> {
  const res = await fetch("/api/voicebank/utau/render", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.arrayBuffer();
}

export async function getBuiltinSingerStatusApi(): Promise<BuiltinSingerStatus> {
  const res = await fetch("/api/voicebank/builtin/status", {
    method: "GET",
    headers: await authHeaders(),
  });
  return handleJson<BuiltinSingerStatus>(res);
}

export async function renderBuiltinSingerWavApi(params: {
  singer_id: number;
  notes: NoteItem[];
  tempos: TempoPoint[];
  ticks_per_beat: number;
}): Promise<ArrayBuffer> {
  const res = await fetch("/api/voicebank/builtin/render", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.arrayBuffer();
}

export async function externalHandoffApi(params: {
  project: KanaProject;
  target_engine: EngineType;
  slot_id?: string | null;
  launch_app?: boolean;
}): Promise<{ path: string; launched: boolean; engine: string }> {
  const res = await fetch("/api/audition/handoff", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      project: params.project,
      target_engine: params.target_engine,
      slot_id: params.slot_id ?? null,
      launch_app: params.launch_app ?? true,
    }),
  });
  return handleJson(res);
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
