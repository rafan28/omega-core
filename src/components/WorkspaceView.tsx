import React, { useState, useEffect, useCallback } from "react";
import { invoke } from "@tauri-apps/api/core";
import { confirm as tauriConfirm } from "@tauri-apps/plugin-dialog";
import {
  IconDeviceDesktop,
  IconPlayerPlay,
  IconPencil,
  IconCopy,
  IconTrash,
  IconPlus,
  IconArrowLeft,
  IconChevronUp,
  IconChevronDown,
  IconRefresh,
  IconStack2,
  IconCheck,
  IconAlertTriangle,
  IconX,
} from "@tabler/icons-react";
import {
  listWorkspacesApi,
  getWorkspaceDetailsApi,
  fetchDesktopStateApi,
  captureWorkspaceApi,
  createWorkspaceApi,
  editWorkspaceApi,
  deleteWorkspaceApi,
  duplicateWorkspaceApi,
  restoreWorkspaceApi,
  type WorkspaceSummary,
  type WorkspaceAppItem,
  type DesktopWindowItem,
} from "../api";

export type WorkspaceSubView = "preview" | "editor" | "list" | "progress";

interface WorkspaceViewProps {
  initialView?: WorkspaceSubView;
  initialWorkspaceName?: string;
  onClose: () => void;
  showToast: (msg: string) => void;
}

export const WorkspaceView: React.FC<WorkspaceViewProps> = ({
  initialView = "list",
  initialWorkspaceName = "",
  onClose,
  showToast,
}) => {
  const [view, setView] = useState<WorkspaceSubView>(initialView);

  // ─── List State ───
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  // ─── Capture Desktop (Standalone Preview) State ───
  const [captureName, setCaptureName] = useState(initialWorkspaceName || "");
  const [captureDesc, setCaptureDesc] = useState("");
  const [captureCategory, setCaptureCategory] = useState("");
  const [desktopWindows, setDesktopWindows] = useState<DesktopWindowItem[]>([]);
  const [selectedIndices, setSelectedIndices] = useState<Set<number>>(new Set());
  const [loadingCapture, setLoadingCapture] = useState(false);
  const [savingCapture, setSavingCapture] = useState(false);

  // ─── Editor State ───
  const [isEditingExisting, setIsEditingExisting] = useState(false);
  const [editOriginalName, setEditOriginalName] = useState("");
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editCategory, setEditCategory] = useState("");
  const [editApps, setEditApps] = useState<WorkspaceAppItem[]>([]);
  const [expandedAppIdx, setExpandedAppIdx] = useState<number | null>(null);
  const [savingEditor, setSavingEditor] = useState(false);
  const [loadingEditorDetails, setLoadingEditorDetails] = useState(false);

  // ─── Editor Re-capture Inline Modal State ───
  const [showRecaptureModal, setShowRecaptureModal] = useState(false);
  const [recaptureWindows, setRecaptureWindows] = useState<DesktopWindowItem[]>([]);
  const [recaptureSelectedIndices, setRecaptureSelectedIndices] = useState<Set<number>>(new Set());
  const [loadingRecapture, setLoadingRecapture] = useState(false);

  // ─── New App Inline Form State ───
  const [showAddForm, setShowAddForm] = useState(false);
  const [newAppName, setNewAppName] = useState("");
  const [newAppTarget, setNewAppTarget] = useState("");
  const [newAppArgs, setNewAppArgs] = useState("");
  const [newAppCwd, setNewAppCwd] = useState("");
  const [newAppState, setNewAppState] = useState<string>("normal");
  const [newAppRectX, setNewAppRectX] = useState<string>("");
  const [newAppRectY, setNewAppRectY] = useState<string>("");
  const [newAppRectW, setNewAppRectW] = useState<string>("");
  const [newAppRectH, setNewAppRectH] = useState<string>("");
  const [newAppMonitor, setNewAppMonitor] = useState("");

  // ─── Duplicate Modal State ───
  const [dupTargetWs, setDupTargetWs] = useState<string | null>(null);
  const [dupNewName, setDupNewName] = useState("");

  // ─── Progress State ───
  const [progressWs, setProgressWs] = useState("");
  const [progressDetails, setProgressDetails] = useState<Array<{ app: string; status: string; target?: string; message?: string }>>([]);
  const [progressSummary, setProgressSummary] = useState("");
  const [isRestoring, setIsRestoring] = useState(false);

  // ─── Load Workspaces ───
  const refreshWorkspaces = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = await listWorkspacesApi();
      setWorkspaces(res.workspaces || []);
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to load workspaces");
    } finally {
      setLoadingList(false);
    }
  }, [showToast]);

  // ─── Load Desktop Windows for Capture Preview ───
  const loadDesktopWindows = useCallback(async () => {
    setLoadingCapture(true);
    try {
      const res = await fetchDesktopStateApi();
      const wins = res.windows || [];
      setDesktopWindows(wins);
      setSelectedIndices(new Set(wins.map((_, i) => i)));
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to read open desktop windows");
    } finally {
      setLoadingCapture(false);
    }
  }, [showToast]);

  useEffect(() => {
    if (view === "list") {
      refreshWorkspaces();
    } else if (view === "preview") {
      loadDesktopWindows();
    }
  }, [view, refreshWorkspaces, loadDesktopWindows]);

  // If opened directly with initialWorkspaceName for editor or progress restore
  const initialActionTriggeredRef = React.useRef<string>("");
  useEffect(() => {
    const triggerKey = `${initialView}:${initialWorkspaceName}`;
    if (initialActionTriggeredRef.current === triggerKey) return;
    if (initialView === "editor" && initialWorkspaceName) {
      initialActionTriggeredRef.current = triggerKey;
      handleStartEditByName(initialWorkspaceName);
    } else if (initialView === "progress" && initialWorkspaceName) {
      initialActionTriggeredRef.current = triggerKey;
      handleRestoreWorkspace(initialWorkspaceName);
    }
  }, [initialView, initialWorkspaceName]);

  // ─── Capture Preview Actions ───
  const handleToggleWindow = (idx: number) => {
    setSelectedIndices((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) {
        next.delete(idx);
      } else {
        next.add(idx);
      }
      return next;
    });
  };

  const handleSaveCapture = async () => {
    const cleanName = captureName.trim();
    if (!cleanName) {
      showToast("Please enter a name for this workspace");
      return;
    }
    const chosen = desktopWindows.filter((_, i) => selectedIndices.has(i));
    if (chosen.length === 0) {
      showToast("Please select at least one application window");
      return;
    }

    setSavingCapture(true);
    try {
      const res = await captureWorkspaceApi(
        cleanName,
        captureDesc.trim() || undefined,
        chosen,
        true,
        captureCategory.trim() || undefined
      );
      showToast(res.message || `Saved workspace '${cleanName}'`);
      refreshWorkspaces();
      setView("list");
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to save workspace");
    } finally {
      setSavingCapture(false);
    }
  };

  // ─── Editor Actions ───
  const handleStartCreate = () => {
    setIsEditingExisting(false);
    setEditOriginalName("");
    setEditName("");
    setEditDesc("");
    setEditCategory("");
    setEditApps([]);
    setExpandedAppIdx(null);
    setShowAddForm(false);
    setView("editor");
  };

  const handleStartEdit = async (ws: WorkspaceSummary) => {
    await handleStartEditByName(ws.name, ws);
  };

  const handleStartEditByName = async (wsName: string, fallback?: WorkspaceSummary) => {
    setIsEditingExisting(true);
    setEditOriginalName(wsName);
    setEditName(wsName);
    setEditDesc(fallback?.description || "");
    setEditCategory(fallback?.category || "");
    setExpandedAppIdx(null);
    setShowAddForm(false);
    setView("editor");
    setLoadingEditorDetails(true);

    try {
      const details = await getWorkspaceDetailsApi(wsName);
      setEditName(details.name);
      setEditDesc(details.description || "");
      setEditCategory(details.category || "");

      const loadedApps: WorkspaceAppItem[] = (details.apps || details.app_details || []).map((a: any) => {
        if (typeof a === "string") {
          return { app_name: a, executable_path: a, state: "normal" };
        }
        return {
          id: a.id,
          app_name: a.app_name || a.name || "Application",
          executable_path: a.executable_path || a.target || a.app_name || "",
          target: a.target || a.executable_path || a.app_name || "",
          args: a.args || "",
          cwd: a.cwd || "",
          state: a.state || "normal",
          rect: a.rect || null,
          monitor: a.monitor || "",
          is_restorable: a.is_restorable ?? true,
          ...(a.browser ? { browser: a.browser } : {}),
          ...(Array.isArray(a.tabs) && a.tabs.length > 0 ? { tabs: a.tabs } : {}),
          ...(a.active_tab_index !== undefined ? { active_tab_index: a.active_tab_index } : {}),
        };
      });

      setEditApps(loadedApps);
    } catch {
      // Fallback from summary
      const rawApps = fallback?.app_details || fallback?.apps || [];
      const fallbackList: WorkspaceAppItem[] = rawApps.map((a: any) => {
        if (typeof a === "string") {
          return { app_name: a, executable_path: a, state: "normal" };
        }
        return {
          app_name: a.app_name || a.name || "App",
          executable_path: a.executable_path || a.target || a.app_name || "",
          args: a.args || "",
          cwd: a.cwd || "",
          state: a.state || "normal",
          rect: a.rect || null,
          monitor: a.monitor || "",
        };
      });
      setEditApps(fallbackList);
    } finally {
      setLoadingEditorDetails(false);
    }
  };

  const handleUpdateAppField = (idx: number, field: keyof WorkspaceAppItem, value: any) => {
    setEditApps((prev) =>
      prev.map((app, i) => {
        if (i !== idx) return app;
        return { ...app, [field]: value };
      })
    );
  };

  const handleUpdateAppRectCoord = (appIdx: number, coordIdx: 0 | 1 | 2 | 3, value: string) => {
    setEditApps((prev) =>
      prev.map((app, i) => {
        if (i !== appIdx) return app;
        const currentRect: [number, number, number, number] =
          app.rect && app.rect.length === 4 ? [...app.rect] : [0, 0, 800, 600];
        const num = value === "" ? 0 : parseInt(value, 10);
        currentRect[coordIdx] = isNaN(num) ? 0 : num;
        return { ...app, rect: currentRect };
      })
    );
  };

  const handleClearAppRect = (appIdx: number) => {
    setEditApps((prev) =>
      prev.map((app, i) => {
        if (i !== appIdx) return app;
        return { ...app, rect: null };
      })
    );
  };

  const handleMoveApp = (idx: number, direction: "up" | "down") => {
    const targetIdx = direction === "up" ? idx - 1 : idx + 1;
    if (targetIdx < 0 || targetIdx >= editApps.length) return;
    setEditApps((prev) => {
      const next = [...prev];
      const temp = next[idx];
      next[idx] = next[targetIdx];
      next[targetIdx] = temp;
      return next;
    });
    if (expandedAppIdx === idx) {
      setExpandedAppIdx(targetIdx);
    } else if (expandedAppIdx === targetIdx) {
      setExpandedAppIdx(idx);
    }
  };

  const handleRemoveAppFromEditor = (idx: number) => {
    setEditApps((prev) => prev.filter((_, i) => i !== idx));
    if (expandedAppIdx === idx) {
      setExpandedAppIdx(null);
    } else if (expandedAppIdx !== null && expandedAppIdx > idx) {
      setExpandedAppIdx(expandedAppIdx - 1);
    }
  };

  const handleAddAppToEditor = () => {
    const aname = newAppName.trim();
    const atarget = newAppTarget.trim() || aname;
    if (!aname) {
      showToast("Please enter an application name");
      return;
    }

    let parsedRect: [number, number, number, number] | null = null;
    if (newAppRectX || newAppRectY || newAppRectW || newAppRectH) {
      const rx = parseInt(newAppRectX, 10) || 0;
      const ry = parseInt(newAppRectY, 10) || 0;
      const rw = parseInt(newAppRectW, 10) || 800;
      const rh = parseInt(newAppRectH, 10) || 600;
      parsedRect = [rx, ry, rw, rh];
    }

    const newApp: WorkspaceAppItem = {
      app_name: aname,
      executable_path: atarget,
      target: atarget,
      args: newAppArgs.trim() || undefined,
      cwd: newAppCwd.trim() || undefined,
      state: newAppState || "normal",
      rect: parsedRect,
      monitor: newAppMonitor.trim() || undefined,
      is_restorable: true,
    };

    setEditApps((prev) => [...prev, newApp]);

    // Reset add form
    setNewAppName("");
    setNewAppTarget("");
    setNewAppArgs("");
    setNewAppCwd("");
    setNewAppState("normal");
    setNewAppRectX("");
    setNewAppRectY("");
    setNewAppRectW("");
    setNewAppRectH("");
    setNewAppMonitor("");
    setShowAddForm(false);
  };

  // ─── Inline Re-capture for Editor ───
  const handleOpenRecapture = async () => {
    setShowRecaptureModal(true);
    setLoadingRecapture(true);
    try {
      const res = await fetchDesktopStateApi();
      const wins = res.windows || [];
      setRecaptureWindows(wins);
      setRecaptureSelectedIndices(new Set(wins.map((_, i) => i)));
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to scan open windows");
    } finally {
      setLoadingRecapture(false);
    }
  };

  const handleApplyRecapture = (mode: "replace" | "append") => {
    const chosen = recaptureWindows.filter((_, i) => recaptureSelectedIndices.has(i));
    if (chosen.length === 0) {
      showToast("Please select at least one window to import");
      return;
    }

    const importedApps: WorkspaceAppItem[] = chosen.map((w) => ({
      app_name: w.app || w.title || "Application",
      executable_path: w.target || w.exe || w.app,
      target: w.target || w.exe || w.app,
      args: w.args || "",
      cwd: w.cwd || "",
      rect: w.rect || null,
      state: w.state || "normal",
      monitor: w.monitor || "",
      is_restorable: w.is_restorable ?? true,
      ...(w.browser ? { browser: w.browser } : {}),
      ...(Array.isArray(w.tabs) && w.tabs.length > 0 ? { tabs: w.tabs } : {}),
      ...(w.active_tab_index !== undefined ? { active_tab_index: w.active_tab_index } : {}),
    }));

    if (mode === "replace") {
      setEditApps(importedApps);
      showToast(`Replaced apps with ${importedApps.length} windows from desktop`);
    } else {
      setEditApps((prev) => [...prev, ...importedApps]);
      showToast(`Appended ${importedApps.length} windows to workspace`);
    }

    setShowRecaptureModal(false);
  };

  // ─── Save Editor Changes ───
  const handleSaveEditor = async () => {
    const cleanName = editName.trim();
    if (!cleanName) {
      showToast("Please enter a workspace name");
      return;
    }

    setSavingEditor(true);
    try {
      if (isEditingExisting) {
        await editWorkspaceApi(editOriginalName, {
          new_name: cleanName !== editOriginalName ? cleanName : undefined,
          description: editDesc.trim() || undefined,
          category: editCategory.trim() || undefined,
          apps: editApps,
        });
        showToast(`Saved changes to workspace '${cleanName}'`);
      } else {
        await createWorkspaceApi(
          cleanName,
          editDesc.trim() || undefined,
          editApps,
          editCategory.trim() || undefined
        );
        showToast(`Created workspace '${cleanName}'`);
      }
      refreshWorkspaces();
      setView("list");
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to save workspace");
    } finally {
      setSavingEditor(false);
    }
  };

  // ─── Duplicate Actions ───
  const handleOpenDuplicate = (wsName: string) => {
    setDupTargetWs(wsName);
    setDupNewName(`${wsName}_copy`);
  };

  const handleConfirmDuplicate = async () => {
    if (!dupTargetWs || !dupNewName.trim()) return;
    try {
      const res = await duplicateWorkspaceApi(dupTargetWs, dupNewName.trim());
      showToast(res.message || `Duplicated workspace as '${dupNewName.trim()}'`);
      setDupTargetWs(null);
      refreshWorkspaces();
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to duplicate workspace");
    }
  };

  // ─── Delete Action ───
  const handleDeleteWorkspace = async (wsName: string) => {
    const promptMessage = `Are you sure you want to delete workspace '${wsName}'?`;
    let confirmed = false;
    const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

    try {
      if (isTauri) {
        await invoke("set_modal_dialog_open", { open: true }).catch(() => {});
        try {
          confirmed = await tauriConfirm(promptMessage, {
            title: "Delete Workspace",
            kind: "warning",
          });
        } finally {
          await invoke("set_modal_dialog_open", { open: false }).catch(() => {});
        }
      } else {
        confirmed = window.confirm(promptMessage);
      }
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Could not open confirmation dialog");
      return;
    }

    if (!confirmed) {
      return;
    }

    try {
      await deleteWorkspaceApi(wsName);
      showToast(`Deleted workspace '${wsName}'`);
      refreshWorkspaces();
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Failed to delete workspace");
    }
  };

  // ─── Restore Action with Progress View ───
  const handleRestoreWorkspace = async (wsName: string) => {
    setProgressWs(wsName);
    setProgressDetails([]);
    setProgressSummary("Restoring applications and positioning windows...");
    setIsRestoring(true);
    setView("progress");

    try {
      const res = await restoreWorkspaceApi(wsName);
      setProgressDetails(res.details || []);
      setProgressSummary(
        res.message ||
          `Completed: ${res.apps_launched || 0} launched, ${res.apps_already_running || 0} active, ${res.apps_failed || 0} failed.`
      );
      if ((res.apps_failed || 0) > 0 && (res.apps_launched || 0) === 0 && (res.apps_already_running || 0) === 0) {
        showToast(`Failed to restore workspace '${wsName}'`);
      } else if ((res.apps_failed || 0) > 0) {
        showToast(`Partially restored '${wsName}' (${res.apps_failed} failed)`);
      } else {
        showToast(`Restored workspace '${wsName}'`);
      }
    } catch (e) {
      const errMsg = e instanceof Error ? e.message : "Failed to restore workspace";
      setProgressSummary(`Restoration failed: ${errMsg}`);
      showToast(errMsg);
    } finally {
      setIsRestoring(false);
    }
  };

  return (
    <div className="omega-workspace-panel" onClick={(e) => e.stopPropagation()}>
      {/* ─── HEADER BAR ─── */}
      <div className="omega-ws-header">
        <div className="omega-ws-header-left">
          {view !== "list" && (
            <button
              type="button"
              className="omega-ws-back-btn"
              onClick={() => setView("list")}
              title="Back to workspaces"
            >
              <IconArrowLeft size={15} stroke={1.7} />
            </button>
          )}
          <span className="omega-ws-title">
            {view === "list" && "Workspaces"}
            {view === "preview" && "Capture desktop"}
            {view === "editor" && (isEditingExisting ? `Edit ${editOriginalName}` : "New workspace")}
            {view === "progress" && `Restore ${progressWs}`}
          </span>
          {view === "list" && workspaces.length > 0 && (
            <span className="omega-ws-count">{workspaces.length}</span>
          )}
        </div>
        <div className="omega-ws-header-actions">
          {view === "list" && (
            <>
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--secondary"
                onClick={() => {
                  setCaptureName("");
                  setCaptureDesc("");
                  setCaptureCategory("");
                  setView("preview");
                }}
                title="Capture open desktop windows into a new workspace"
              >
                <IconDeviceDesktop size={14} stroke={1.7} />
                <span>Capture desktop</span>
              </button>
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--primary"
                onClick={handleStartCreate}
                title="Create a workspace manually"
              >
                <IconPlus size={14} stroke={1.8} />
                <span>New workspace</span>
              </button>
            </>
          )}
          <button
            type="button"
            className="omega-ws-close-btn"
            onClick={onClose}
            title="Close (Esc)"
          >
            <IconX size={15} stroke={1.7} />
          </button>
        </div>
      </div>

      {/* ─── SUB-VIEW 1: LIST WORKSPACES ─── */}
      {view === "list" && (
        <div className="omega-ws-body">
          {loadingList ? (
            <div className="omega-ws-loading">
              <div className="omega-btn-spinner" />
              <span>Loading workspaces</span>
            </div>
          ) : workspaces.length === 0 ? (
            <div className="omega-ws-empty">
              <div className="omega-ws-empty-icon">
                <IconStack2 size={17} stroke={1.7} />
              </div>
              <div className="omega-ws-empty-title">No workspaces yet</div>
              <div className="omega-ws-empty-sub">
                Capture your open windows into a workspace, then restore the same layout later.
              </div>
              <div className="omega-ws-empty-actions">
                <button
                  type="button"
                  className="omega-ws-btn omega-ws-btn--primary"
                  onClick={() => setView("preview")}
                >
                  <IconDeviceDesktop size={14} stroke={1.7} />
                  <span>Capture desktop</span>
                </button>
                <button
                  type="button"
                  className="omega-ws-btn omega-ws-btn--secondary"
                  onClick={handleStartCreate}
                >
                  <IconPlus size={14} stroke={1.8} />
                  <span>New workspace</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="omega-ws-cards-list">
              {workspaces.map((ws) => {
                const isPreconfigured = ["coding", "study", "gaming"].includes(ws.name.toLowerCase());
                const missingCount = ws.missing_apps?.length || 1;
                return (
                  <div key={ws.name} className="omega-ws-card">
                    <div className="omega-ws-card-main">
                      <div className="omega-ws-card-top">
                        <span className="omega-ws-card-name">{ws.name}</span>
                        <span className="omega-ws-card-count">
                          {ws.app_count} app{ws.app_count === 1 ? "" : "s"}
                        </span>
                        {ws.category && (
                          <span className="omega-ws-badge">{ws.category}</span>
                        )}
                        {isPreconfigured && (
                          <span className="omega-ws-badge">System</span>
                        )}
                        <span
                          className={`omega-ws-badge ${
                            ws.is_restorable ? "omega-ws-badge--ok" : "omega-ws-badge--warn"
                          }`}
                        >
                          {ws.is_restorable
                            ? "Restorable"
                            : `Missing ${missingCount} app${missingCount === 1 ? "" : "s"}`}
                        </span>
                      </div>

                      {ws.description && (
                        <div className="omega-ws-card-desc">{ws.description}</div>
                      )}

                      {!ws.is_restorable && ws.missing_apps && ws.missing_apps.length > 0 && (
                        <div className="omega-ws-card-missing">
                          Missing: {ws.missing_apps.join(", ")}
                        </div>
                      )}

                      {ws.apps.length > 0 && (
                        <div className="omega-ws-apps-pills">
                          {ws.apps.map((app, ai) => (
                            <span key={ai} className="omega-ws-app-pill">
                              {app}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="omega-ws-card-actions">
                      <button
                        type="button"
                        className="omega-ws-action-btn omega-ws-action-btn--restore"
                        onClick={() => handleRestoreWorkspace(ws.name)}
                        title={`Restore ${ws.name}`}
                      >
                        <IconPlayerPlay size={13} stroke={1.8} className="omega-ws-action-icon" />
                        <span>Restore</span>
                      </button>
                      <button
                        type="button"
                        className="omega-ws-action-btn"
                        onClick={() => handleStartEdit(ws)}
                        title="Edit workspace"
                        aria-label={`Edit ${ws.name}`}
                      >
                        <IconPencil size={13} stroke={1.7} />
                      </button>
                      <button
                        type="button"
                        className="omega-ws-action-btn"
                        onClick={() => handleOpenDuplicate(ws.name)}
                        title="Duplicate workspace"
                        aria-label={`Duplicate ${ws.name}`}
                      >
                        <IconCopy size={13} stroke={1.7} />
                      </button>
                      <button
                        type="button"
                        className="omega-ws-action-btn omega-ws-action-btn--danger"
                        onClick={() => handleDeleteWorkspace(ws.name)}
                        title="Delete workspace"
                        aria-label={`Delete ${ws.name}`}
                      >
                        <IconTrash size={13} stroke={1.7} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ─── SUB-VIEW 2: CAPTURE DESKTOP PREVIEW ─── */}
      {view === "preview" && (
        <div className="omega-ws-body">
          <div className="omega-ws-form-section">
            <div className="omega-ws-form-row">
              <div className="omega-ws-field">
                <label className="omega-ws-field-label">Workspace name</label>
                <input
                  className="omega-ws-input"
                  placeholder="e.g. daily_desk"
                  value={captureName}
                  onChange={(e) => setCaptureName(e.target.value)}
                  autoFocus
                />
              </div>
              <div className="omega-ws-field">
                <label className="omega-ws-field-label">Category</label>
                <input
                  className="omega-ws-input"
                  placeholder="e.g. Work, Dev"
                  value={captureCategory}
                  onChange={(e) => setCaptureCategory(e.target.value)}
                />
              </div>
              <div className="omega-ws-field">
                <label className="omega-ws-field-label">Description</label>
                <input
                  className="omega-ws-input"
                  placeholder="Optional"
                  value={captureDesc}
                  onChange={(e) => setCaptureDesc(e.target.value)}
                />
              </div>
            </div>
          </div>

          <div className="omega-ws-section-title">
            <span>Open windows ({selectedIndices.size} of {desktopWindows.length})</span>
            <div className="omega-ws-section-actions">
              <button
                type="button"
                className="omega-ws-link-btn"
                onClick={() => setSelectedIndices(new Set(desktopWindows.map((_, i) => i)))}
              >
                Select all
              </button>
              <button
                type="button"
                className="omega-ws-link-btn"
                onClick={() => setSelectedIndices(new Set())}
              >
                Clear
              </button>
              <button
                type="button"
                className="omega-ws-link-btn"
                onClick={loadDesktopWindows}
                disabled={loadingCapture}
              >
                <IconRefresh size={12} stroke={1.8} />
                <span>{loadingCapture ? "Scanning" : "Rescan"}</span>
              </button>
            </div>
          </div>

          {loadingCapture ? (
            <div className="omega-ws-loading">
              <div className="omega-btn-spinner" />
              <span>Scanning open windows</span>
            </div>
          ) : desktopWindows.length === 0 ? (
            <div className="omega-ws-empty-sub" style={{ padding: "4px 8px 6px" }}>
              No open application windows found. Open the apps you want to capture, then rescan.
            </div>
          ) : (
            <div className="omega-ws-windows-list">
              {desktopWindows.map((win, idx) => {
                const isChecked = selectedIndices.has(idx);
                return (
                  <div
                    key={idx}
                    className={`omega-ws-window-row ${isChecked ? "omega-ws-window-row--selected" : ""}`}
                    onClick={() => handleToggleWindow(idx)}
                  >
                    <input
                      type="checkbox"
                      className="omega-ws-checkbox"
                      checked={isChecked}
                      onChange={() => handleToggleWindow(idx)}
                      onClick={(e) => e.stopPropagation()}
                    />
                    <div className="omega-ws-window-info">
                      <div className="omega-ws-win-title">
                        <strong>{win.app}</strong>
                        {win.title && <span className="omega-ws-win-sub"> — {win.title}</span>}
                      </div>
                      <div className="omega-ws-win-meta">
                        Target: <code>{win.target || win.exe || win.app}</code>
                        {win.state === "maximized" && <span> · Maximized</span>}
                        {win.monitor && <span> · {win.monitor}</span>}
                        {win.tabs && win.tabs.length > 0 && <span> · {win.tabs.length} tabs</span>}
                        {win.args && <span> · Args: {win.args}</span>}
                      </div>
                    </div>
                    <div className="omega-ws-win-status">
                      {win.is_restorable ? (
                        <span className="omega-ws-badge omega-ws-badge--ok">Restorable</span>
                      ) : (
                        <span className="omega-ws-badge omega-ws-badge--warn" title={win.unreliable_reason || ""}>
                          Unresolvable
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <div className="omega-ws-footer-bar">
            <button
              type="button"
              className="omega-ws-btn omega-ws-btn--ghost"
              onClick={() => setView("list")}
              disabled={savingCapture}
            >
              Cancel
            </button>
            <button
              type="button"
              className="omega-ws-btn omega-ws-btn--primary"
              onClick={handleSaveCapture}
              disabled={savingCapture || selectedIndices.size === 0 || !captureName.trim()}
            >
              {savingCapture ? "Saving…" : `Save workspace (${selectedIndices.size})`}
            </button>
          </div>
        </div>
      )}

      {/* ─── SUB-VIEW 3: WORKSPACE EDITOR (FULL PROPERTY EDITING) ─── */}
      {view === "editor" && (
        <div className="omega-ws-body">
          {loadingEditorDetails && (
            <div className="omega-ws-loading omega-ws-loading--inline">
              <div className="omega-btn-spinner" />
              <span>Loading workspace configuration...</span>
            </div>
          )}

          {/* Workspace Metadata Section */}
          <div className="omega-ws-form-section">
            <div className="omega-ws-form-grid">
              <div className="omega-ws-field">
                <label className="omega-ws-field-label">Workspace Name *</label>
                <input
                  className="omega-ws-input"
                  placeholder="Workspace name (e.g. dev_desk)"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  autoFocus
                />
              </div>
              <div className="omega-ws-field">
                <label className="omega-ws-field-label">Category</label>
                <input
                  className="omega-ws-input"
                  placeholder="Category (e.g. Work, Dev, Personal)"
                  value={editCategory}
                  onChange={(e) => setEditCategory(e.target.value)}
                />
              </div>
              <div className="omega-ws-field omega-ws-field--full">
                <label className="omega-ws-field-label">Description</label>
                <input
                  className="omega-ws-input"
                  placeholder="Optional description"
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                />
              </div>
            </div>
          </div>

          {/* Quick Toolbar */}
          <div className="omega-ws-section-title">
            <span>Applications ({editApps.length})</span>
            <div className="omega-ws-section-actions">
              <button
                type="button"
                className="omega-ws-link-btn"
                onClick={handleOpenRecapture}
                title="Scan open desktop windows and import them"
              >
                <IconDeviceDesktop size={12} stroke={1.7} />
                <span>Re-capture</span>
              </button>
              <button
                type="button"
                className="omega-ws-link-btn"
                onClick={() => setShowAddForm((prev) => !prev)}
              >
                {showAddForm ? "Close" : "Add app"}
              </button>
            </div>
          </div>

          {/* Applications Editor List */}
          {editApps.length === 0 && !showAddForm ? (
            <div className="omega-ws-empty-sub" style={{ padding: "2px 8px 4px" }}>
              No applications yet. Use <strong>Add app</strong> or <strong>Re-capture</strong> to import open windows.
            </div>
          ) : (
            <div className="omega-ws-apps-editor-list">
              {editApps.map((app, idx) => {
                const isExpanded = expandedAppIdx === idx;
                const rect = app.rect;
                return (
                  <div key={idx} className={`omega-ws-app-card ${isExpanded ? "omega-ws-app-card--expanded" : ""}`}>
                    {/* Header Row */}
                    <div className="omega-ws-app-card-header" onClick={() => setExpandedAppIdx(isExpanded ? null : idx)}>
                      <div className="omega-ws-app-order-btns" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          className="omega-ws-order-btn"
                          disabled={idx === 0}
                          onClick={() => handleMoveApp(idx, "up")}
                          title="Move up in launch order"
                        >
                          <IconChevronUp size={12} stroke={1.8} />
                        </button>
                        <button
                          type="button"
                          className="omega-ws-order-btn"
                          disabled={idx === editApps.length - 1}
                          onClick={() => handleMoveApp(idx, "down")}
                          title="Move down in launch order"
                        >
                          <IconChevronDown size={12} stroke={1.8} />
                        </button>
                      </div>

                      <div className="omega-ws-app-card-title-row">
                        <span className="omega-ws-app-card-name">{app.app_name}</span>
                        <span className="omega-ws-app-card-target">({app.executable_path || app.target})</span>
                        <span className={`omega-ws-badge omega-ws-badge--state-${app.state || "normal"}`}>
                          {app.state || "normal"}
                        </span>
                        {rect && (
                          <span className="omega-ws-badge omega-ws-badge--rect">
                            [{rect.join(", ")}]
                          </span>
                        )}
                        {app.monitor && (
                          <span className="omega-ws-badge omega-ws-badge--mon">
                            {app.monitor}
                          </span>
                        )}
                      </div>

                      <div className="omega-ws-app-card-ctrls" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          className="omega-ws-mini-btn"
                          onClick={() => setExpandedAppIdx(isExpanded ? null : idx)}
                          title={isExpanded ? "Collapse details" : "Edit details and geometry"}
                        >
                          {isExpanded ? <IconChevronUp size={12} stroke={1.8} /> : <IconChevronDown size={12} stroke={1.8} />}
                          <span>{isExpanded ? "Collapse" : "Details"}</span>
                        </button>
                        <button
                          type="button"
                          className="omega-ws-del-icon-btn"
                          onClick={() => handleRemoveAppFromEditor(idx)}
                          title="Remove application"
                        >
                          <IconX size={13} stroke={1.8} />
                        </button>
                      </div>
                    </div>

                    {/* Expanded Detail Configuration Grid */}
                    {isExpanded && (
                      <div className="omega-ws-app-card-body" onClick={(e) => e.stopPropagation()}>
                        <div className="omega-ws-field-grid">
                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">Display Name</label>
                            <input
                              className="omega-ws-input"
                              value={app.app_name}
                              onChange={(e) => handleUpdateAppField(idx, "app_name", e.target.value)}
                            />
                          </div>

                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">Launch Target / Executable *</label>
                            <input
                              className="omega-ws-input"
                              placeholder="e.g. code, chrome, wt, C:\path\app.exe"
                              value={app.executable_path}
                              onChange={(e) => {
                                handleUpdateAppField(idx, "executable_path", e.target.value);
                                handleUpdateAppField(idx, "target", e.target.value);
                              }}
                            />
                          </div>

                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">CLI Launch Arguments</label>
                            <input
                              className="omega-ws-input"
                              placeholder="e.g. --new-window C:\my_folder"
                              value={app.args || ""}
                              onChange={(e) => handleUpdateAppField(idx, "args", e.target.value)}
                            />
                          </div>

                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">Working Directory (cwd)</label>
                            <input
                              className="omega-ws-input"
                              placeholder="e.g. C:\projects\my_app"
                              value={app.cwd || ""}
                              onChange={(e) => handleUpdateAppField(idx, "cwd", e.target.value)}
                            />
                          </div>

                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">Window State</label>
                            <select
                              className="omega-ws-select"
                              value={app.state || "normal"}
                              onChange={(e) => handleUpdateAppField(idx, "state", e.target.value)}
                            >
                              <option value="normal">Normal Window</option>
                              <option value="maximized">Maximized</option>
                              <option value="minimized">Minimized</option>
                            </select>
                          </div>

                          <div className="omega-ws-field">
                            <label className="omega-ws-field-label">Monitor Assignment</label>
                            <input
                              className="omega-ws-input"
                              placeholder="e.g. \\.\DISPLAY1 or Primary"
                              value={app.monitor || ""}
                              onChange={(e) => handleUpdateAppField(idx, "monitor", e.target.value)}
                            />
                          </div>
                        </div>

                        {/* Geometry / Rect Configuration */}
                        <div className="omega-ws-rect-section">
                          <div className="omega-ws-rect-header">
                            <label className="omega-ws-field-label">Window Geometry (Rect: X, Y, Width, Height)</label>
                            {rect ? (
                              <button
                                type="button"
                                className="omega-ws-link-btn"
                                onClick={() => handleClearAppRect(idx)}
                              >
                                Clear Geometry (Use OS Default)
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="omega-ws-link-btn"
                                onClick={() => handleUpdateAppField(idx, "rect", [100, 100, 1024, 768])}
                              >
                                + Set Custom Geometry
                              </button>
                            )}
                          </div>

                          {rect && (
                            <div className="omega-ws-rect-inputs">
                              <div className="omega-ws-rect-input-item">
                                <span>X:</span>
                                <input
                                  type="number"
                                  className="omega-ws-input omega-ws-input--rect"
                                  value={rect[0]}
                                  onChange={(e) => handleUpdateAppRectCoord(idx, 0, e.target.value)}
                                />
                              </div>
                              <div className="omega-ws-rect-input-item">
                                <span>Y:</span>
                                <input
                                  type="number"
                                  className="omega-ws-input omega-ws-input--rect"
                                  value={rect[1]}
                                  onChange={(e) => handleUpdateAppRectCoord(idx, 1, e.target.value)}
                                />
                              </div>
                              <div className="omega-ws-rect-input-item">
                                <span>W:</span>
                                <input
                                  type="number"
                                  className="omega-ws-input omega-ws-input--rect"
                                  value={rect[2]}
                                  onChange={(e) => handleUpdateAppRectCoord(idx, 2, e.target.value)}
                                />
                              </div>
                              <div className="omega-ws-rect-input-item">
                                <span>H:</span>
                                <input
                                  type="number"
                                  className="omega-ws-input omega-ws-input--rect"
                                  value={rect[3]}
                                  onChange={(e) => handleUpdateAppRectCoord(idx, 3, e.target.value)}
                                />
                              </div>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {/* Add Application Form */}
          {showAddForm && (
            <div className="omega-ws-add-app-box">
              <div className="omega-ws-add-label">+ Add New Application to Workspace</div>
              <div className="omega-ws-field-grid">
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">App Display Name *</label>
                  <input
                    className="omega-ws-input"
                    placeholder="e.g. Visual Studio Code, Chrome"
                    value={newAppName}
                    onChange={(e) => setNewAppName(e.target.value)}
                    autoFocus
                  />
                </div>
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">Target / Executable *</label>
                  <input
                    className="omega-ws-input"
                    placeholder="e.g. code, chrome, wt, C:\path\app.exe"
                    value={newAppTarget}
                    onChange={(e) => setNewAppTarget(e.target.value)}
                  />
                </div>
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">Arguments (args)</label>
                  <input
                    className="omega-ws-input"
                    placeholder="e.g. C:\workspace --new-window"
                    value={newAppArgs}
                    onChange={(e) => setNewAppArgs(e.target.value)}
                  />
                </div>
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">Working Directory (cwd)</label>
                  <input
                    className="omega-ws-input"
                    placeholder="e.g. C:\projects"
                    value={newAppCwd}
                    onChange={(e) => setNewAppCwd(e.target.value)}
                  />
                </div>
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">Window State</label>
                  <select
                    className="omega-ws-select"
                    value={newAppState}
                    onChange={(e) => setNewAppState(e.target.value)}
                  >
                    <option value="normal">Normal Window</option>
                    <option value="maximized">Maximized</option>
                    <option value="minimized">Minimized</option>
                  </select>
                </div>
                <div className="omega-ws-field">
                  <label className="omega-ws-field-label">Monitor</label>
                  <input
                    className="omega-ws-input"
                    placeholder="e.g. Primary"
                    value={newAppMonitor}
                    onChange={(e) => setNewAppMonitor(e.target.value)}
                  />
                </div>
              </div>

              <div className="omega-ws-rect-section">
                <label className="omega-ws-field-label">Optional Window Geometry [X, Y, Width, Height]:</label>
                <div className="omega-ws-rect-inputs">
                  <div className="omega-ws-rect-input-item">
                    <span>X:</span>
                    <input
                      type="number"
                      className="omega-ws-input omega-ws-input--rect"
                      placeholder="0"
                      value={newAppRectX}
                      onChange={(e) => setNewAppRectX(e.target.value)}
                    />
                  </div>
                  <div className="omega-ws-rect-input-item">
                    <span>Y:</span>
                    <input
                      type="number"
                      className="omega-ws-input omega-ws-input--rect"
                      placeholder="0"
                      value={newAppRectY}
                      onChange={(e) => setNewAppRectY(e.target.value)}
                    />
                  </div>
                  <div className="omega-ws-rect-input-item">
                    <span>W:</span>
                    <input
                      type="number"
                      className="omega-ws-input omega-ws-input--rect"
                      placeholder="800"
                      value={newAppRectW}
                      onChange={(e) => setNewAppRectW(e.target.value)}
                    />
                  </div>
                  <div className="omega-ws-rect-input-item">
                    <span>H:</span>
                    <input
                      type="number"
                      className="omega-ws-input omega-ws-input--rect"
                      placeholder="600"
                      value={newAppRectH}
                      onChange={(e) => setNewAppRectH(e.target.value)}
                    />
                  </div>
                </div>
              </div>

              <div className="omega-ws-add-actions">
                <button
                  type="button"
                  className="omega-ws-btn omega-ws-btn--ghost"
                  onClick={() => setShowAddForm(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="omega-ws-btn omega-ws-btn--secondary"
                  onClick={handleAddAppToEditor}
                  disabled={!newAppName.trim()}
                >
                  Confirm & Add to Apps
                </button>
              </div>
            </div>
          )}

          {/* Footer Bar */}
          <div className="omega-ws-footer-bar">
            <button
              type="button"
              className="omega-ws-btn omega-ws-btn--ghost"
              onClick={() => setView("list")}
              disabled={savingEditor}
            >
              Cancel
            </button>
            <button
              type="button"
              className="omega-ws-btn omega-ws-btn--primary"
              onClick={handleSaveEditor}
              disabled={savingEditor || !editName.trim()}
            >
              {savingEditor ? "Saving…" : "Save workspace"}
            </button>
          </div>
        </div>
      )}

      {/* ─── SUB-VIEW 4: RESTORATION PROGRESS ─── */}
      {view === "progress" && (
        <div className="omega-ws-body">
          <div className="omega-ws-progress-banner">
            <div className="omega-ws-progress-title">
              {isRestoring ? (
                <>
                  <div className="omega-btn-spinner" />
                  <span>Restoring workspace</span>
                </>
              ) : (
                <>
                  <IconCheck size={15} stroke={1.9} style={{ color: "var(--ok)" }} />
                  <span>Restore finished</span>
                </>
              )}
            </div>
            <div className="omega-ws-progress-summary">{progressSummary}</div>
          </div>

          {progressDetails.length > 0 && (
            <div className="omega-ws-progress-list">
              {progressDetails.map((item, idx) => {
                const isOk = item.status === "launching" || item.status === "already_running";
                const isRunning = item.status === "already_running";
                return (
                  <div key={idx} className="omega-ws-progress-item">
                    <span className="omega-ws-progress-status-icon" style={{ color: isOk ? "var(--ok)" : "var(--warn)" }}>
                      {isOk ? <IconCheck size={14} stroke={1.9} /> : <IconAlertTriangle size={14} stroke={1.7} />}
                    </span>
                    <div className="omega-ws-progress-item-text">
                      <div className="omega-ws-progress-item-name">{item.app}</div>
                      <div className="omega-ws-progress-item-sub">
                        {item.message || (isRunning ? "Already running (reused existing window)" : item.status)}
                      </div>
                    </div>
                    <span
                      className={`omega-ws-badge ${
                        isRunning
                          ? "omega-ws-badge--info"
                          : isOk
                          ? "omega-ws-badge--ok"
                          : "omega-ws-badge--danger"
                      }`}
                    >
                      {isRunning ? "Active" : isOk ? "Launched" : "Failed"}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          <div className="omega-ws-footer-bar">
            <button
              type="button"
              className="omega-ws-btn omega-ws-btn--primary"
              onClick={() => setView("list")}
              disabled={isRestoring}
            >
              Done
            </button>
          </div>
        </div>
      )}

      {/* ─── MODAL: RE-CAPTURE WINDOWS FOR CURRENT WORKSPACE ─── */}
      {showRecaptureModal && (
        <div className="omega-ws-modal-overlay" onClick={() => setShowRecaptureModal(false)}>
          <div className="omega-ws-modal-card omega-ws-modal-card--wide" onClick={(e) => e.stopPropagation()}>
            <div className="omega-ws-modal-title">
              <IconDeviceDesktop size={15} stroke={1.7} style={{ marginRight: 6, verticalAlign: "middle", color: "var(--text-2)" }} />
              Re-capture Open Desktop Windows
            </div>
            <div className="omega-ws-modal-sub">
              Select which currently running applications to import into <strong>{editName || "this workspace"}</strong>.
            </div>

            {loadingRecapture ? (
              <div className="omega-ws-loading">
                <div className="omega-btn-spinner" />
                <span>Scanning desktop windows...</span>
              </div>
            ) : recaptureWindows.length === 0 ? (
              <div className="omega-ws-empty-sub">No open application windows found.</div>
            ) : (
              <div className="omega-ws-windows-list omega-ws-windows-list--compact">
                {recaptureWindows.map((win, idx) => {
                  const isChecked = recaptureSelectedIndices.has(idx);
                  return (
                    <div
                      key={idx}
                      className={`omega-ws-window-row ${isChecked ? "omega-ws-window-row--selected" : ""}`}
                      onClick={() => {
                        setRecaptureSelectedIndices((prev) => {
                          const next = new Set(prev);
                          if (next.has(idx)) next.delete(idx);
                          else next.add(idx);
                          return next;
                        });
                      }}
                    >
                      <input
                        type="checkbox"
                        className="omega-ws-checkbox"
                        checked={isChecked}
                        onChange={() => {}}
                        onClick={(e) => e.stopPropagation()}
                      />
                      <div className="omega-ws-window-info">
                        <div className="omega-ws-win-title">
                          <strong>{win.app}</strong>
                          {win.title && <span className="omega-ws-win-sub"> — {win.title}</span>}
                        </div>
                        <div className="omega-ws-win-meta">
                          Target: <code>{win.target || win.exe || win.app}</code>
                          {win.state === "maximized" && <span> · Maximized</span>}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="omega-ws-modal-actions">
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--ghost"
                onClick={() => setShowRecaptureModal(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--secondary"
                onClick={() => handleApplyRecapture("append")}
                disabled={recaptureSelectedIndices.size === 0}
              >
                Append ({recaptureSelectedIndices.size})
              </button>
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--primary"
                onClick={() => handleApplyRecapture("replace")}
                disabled={recaptureSelectedIndices.size === 0}
              >
                Replace All ({recaptureSelectedIndices.size})
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ─── MODAL: DUPLICATE WORKSPACE ─── */}
      {dupTargetWs && (
        <div className="omega-ws-modal-overlay" onClick={() => setDupTargetWs(null)}>
          <div className="omega-ws-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="omega-ws-modal-title">Duplicate Workspace</div>
            <div className="omega-ws-modal-sub">
              Create an identical copy of <strong>{dupTargetWs}</strong> with all its applications and window geometry.
            </div>
            <input
              className="omega-ws-input"
              placeholder="New workspace name"
              value={dupNewName}
              onChange={(e) => setDupNewName(e.target.value)}
              autoFocus
              onKeyDown={(e) => {
                if (e.key === "Enter") handleConfirmDuplicate();
              }}
            />
            <div className="omega-ws-modal-actions">
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--ghost"
                onClick={() => setDupTargetWs(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="omega-ws-btn omega-ws-btn--primary"
                onClick={handleConfirmDuplicate}
                disabled={!dupNewName.trim() || dupNewName.trim().toLowerCase() === dupTargetWs.toLowerCase()}
              >
                Duplicate
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
