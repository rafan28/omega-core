export type Mode = "search" | "action" | "ai" | "memory";

export interface SearchItem {
  id: string;
  title: string;
  type: "app" | "file" | "folder" | "settings" | "action" | "workspace" | "ai";
  sub: string;
  path?: string;
  target?: string;
  command?: string;
  uwp?: boolean;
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
