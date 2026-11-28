export type InteractionMode = "launcher" | "web" | "ai";

export type Mode = "search" | "action" | "ai" | "memory";

export interface SearchItem {
  id: string;
  title: string;
  type: "app" | "file" | "folder" | "settings" | "action" | "workspace" | "ai" | "history";
  sub: string;
  path?: string;
  target?: string;
  command?: string;
  uwp?: boolean;
  action?: string;
  file_name?: string;
  icon?: string;
}

export interface WebSuggestion {
  type: "history" | "search" | "bookmark" | "app" | "url";
  title: string;
  url?: string;
  domain?: string;
  query: string;
  sub?: string;
  is_strong_match?: boolean;
  visit_count?: number;
  path?: string;
  command?: string;
  target?: string;
  id?: string;
  icon?: string;
}

export interface PlanStep {
  tool: string;
  args: Record<string, unknown>;
  describe: string;
}

export interface Plan {
  intent: string;
  say: string;
  steps: PlanStep[];
}

export interface PlanOutcome {
  tool: string;
  args: Record<string, unknown>;
  status: "executed" | "confirmed_needed" | "failed" | "blocked";
  message: string;
  verification: Record<string, unknown>;
  reversible: boolean;
  undo_data: Record<string, unknown> | null;
}

export interface LaunchResult {
  kind: "done" | "ai" | "info";
  success?: boolean;
  message?: string;
  query?: string;
  action?: string;
  path?: string;
  file_name?: string;
  title?: string;
}

export interface ActiveFileContext {
  path: string;
  name: string;
  ext?: string;
  size_bytes?: number;
}

export interface DocumentInfo {
  path: string;
  name: string;
  ext: string;
  size_bytes: number;
  total_pages: number;
  char_count: number;
  word_count: number;
  is_scanned: boolean;
  is_encrypted: boolean;
  can_extract: boolean;
  error?: string | null;
}

export interface PlanResponse {
  plan: Plan;
  risk: "safe" | "confirm" | "forbidden";
  needs_confirmation: boolean;
  error?: string;
}

export interface ExecuteResponse {
  needs_confirmation: boolean;
  risk?: string;
  plan?: Plan;
  intent?: string;
  say?: string;
  outcomes?: PlanOutcome[];
  success?: boolean;
}

export interface HotkeyConfig {
  hotkey: string;
  hotkey_fallback: string;
  hotkey_web?: string;
  hotkey_web_fallback?: string;
  double_press_ms: number;
}
