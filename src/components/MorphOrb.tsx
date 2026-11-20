import React, { useState, useRef, useEffect, useCallback, useMemo } from "react";
import { streamChat, planAction, executeAction, fetchContext } from "../api";
import type { Plan, PlanOutcome } from "../types";
import { HandoffBeam } from "./handoff-beam";

export interface MorphOrbProps {
  onClose: () => void;
  onSwitchToLauncher: () => void;
  initialQuery?: string;
  backendUp: boolean;
  showToast: (msg: string) => void;
}

type OrbState = "idle" | "morphing-to-orb" | "thinking" | "morphing-to-card" | "card";

const STATUS_LABELS = [
  "Thinking",
  "Searching",
  "Analyzing",
  "Composing",
];

const AI_SUGGESTIONS = [
  "Summarize what I worked on today",
  "Activate Study Mode",
  "Activate Gaming Mode",
  "Restore coding workspace",
  "Open Task Manager",
  "Take a screenshot",
];

export function MorphOrb({
  onClose,
  onSwitchToLauncher,
  initialQuery = "",
  backendUp,
  showToast,
}: MorphOrbProps) {
  const [state, setState] = useState<OrbState>("idle");
  const [inputVal, setInputVal] = useState(initialQuery);
  const [activeQuery, setActiveQuery] = useState("");
  const [statusIndex, setStatusIndex] = useState(0);
  const [answerText, setAnswerText] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // Plan state if query triggered a deterministic computer action
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planOutcomes, setPlanOutcomes] = useState<PlanOutcome[]>([]);
  const [planRunning, setPlanRunning] = useState(false);
  const [planAllOk, setPlanAllOk] = useState(false);
  const [planTitle, setPlanTitle] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const statusTimerRef = useRef<number>();
  const isExecutingRef = useRef(false);

  // Focus input on mount or when returning to idle
  useEffect(() => {
    if (state === "idle") {
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  }, [state]);

  // Cycle thinking status messages smoothly
  useEffect(() => {
    if (state === "thinking") {
      setStatusIndex(0);
      statusTimerRef.current = window.setInterval(() => {
        setStatusIndex((prev) => (prev + 1) % STATUS_LABELS.length);
      }, 1200);
    } else {
      clearInterval(statusTimerRef.current);
    }
    return () => clearInterval(statusTimerRef.current);
  }, [state]);

  // If initialQuery is provided on mount, trigger submit
  useEffect(() => {
    if (initialQuery && initialQuery.trim() && state === "idle") {
      handleSubmit(initialQuery);
    }
  }, []);

  const handleSubmit = useCallback(async (queryToRun?: string) => {
    const q = (queryToRun ?? inputVal).trim();
    if (!q || isExecutingRef.current) return;

    isExecutingRef.current = true;
    setActiveQuery(q);
    setErrorMsg(null);
    setAnswerText("");
    setPlan(null);
    setPlanOutcomes([]);
    setPlanRunning(false);
    setPlanAllOk(false);
    setCopied(false);

    // 1. Transition from pill to orb
    setState("morphing-to-orb");

    // Wait for morph animation into orb
    await new Promise((r) => setTimeout(r, 280));
    setState("thinking");

    let streamedSoFar = "";
    try {
      // Warm context in parallel
      fetchContext().catch(() => {});

      // Check if this routes to a deterministic tool plan
      let planHandled = false;
      try {
        const planRes = await planAction(q);
        if (planRes && planRes.plan && planRes.plan.steps.length > 0) {
          planHandled = true;
          if (planRes.needs_confirmation) {
            setPlan(planRes.plan);
            setPlanTitle(planRes.plan.intent.replace(/_/g, " "));
            // Morph to card to show confirmation
            setState("morphing-to-card");
            await new Promise((r) => setTimeout(r, 260));
            setState("card");
            isExecutingRef.current = false;
            return;
          }

          // Safe action: execute directly
          const execRes = await executeAction(q, true);
          setPlan(execRes.plan ?? planRes.plan);
          setPlanOutcomes(execRes.outcomes ?? []);
          setPlanAllOk(execRes.success ?? false);
          setPlanTitle((execRes.plan ?? planRes.plan).intent.replace(/_/g, " "));

          setState("morphing-to-card");
          await new Promise((r) => setTimeout(r, 260));
          setState("card");
          isExecutingRef.current = false;
          return;
        }
      } catch (err) {
        console.warn("Action planner check skipped, streaming chat:", err);
      }

      // If not an action plan, stream from local LLM chat endpoint
      if (!planHandled) {
        setIsStreaming(true);

        const fullResponse = await streamChat(q, (tok) => {
          streamedSoFar += tok;
          setAnswerText(streamedSoFar);
        });

        setAnswerText(fullResponse || streamedSoFar || "Done.");
        setIsStreaming(false);

        // Transition from orb to answer card
        setState("morphing-to-card");
        await new Promise((r) => setTimeout(r, 260));
        setState("card");
      }
    } catch (err: unknown) {
      console.error("AI prompt execution error:", err);
      const msg = err instanceof Error ? err.message : String(err);
      setErrorMsg(msg);
      setState("morphing-to-card");
      await new Promise((r) => setTimeout(r, 260));
      setState("card");
    } finally {
      setIsStreaming(false);
      isExecutingRef.current = false;
    }
  }, [inputVal]);

  const handleRunConfirmedPlan = useCallback(async () => {
    if (!activeQuery || !plan) return;
    setPlanRunning(true);
    try {
      const res = await executeAction(activeQuery, true);
      setPlan(res.plan ?? plan);
      setPlanOutcomes(res.outcomes ?? []);
      setPlanAllOk(res.success ?? false);
      setPlanTitle((res.plan ?? plan)?.intent.replace(/_/g, " ") || "");
      showToast("Plan executed successfully");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Plan execution failed");
    } finally {
      setPlanRunning(false);
    }
  }, [activeQuery, plan, showToast]);

  const handleNewQuestion = useCallback(() => {
    setState("idle");
    setInputVal("");
    setActiveQuery("");
    setAnswerText("");
    setErrorMsg(null);
    setPlan(null);
    setPlanOutcomes([]);
    setPlanRunning(false);
    setPlanAllOk(false);
    setCopied(false);
    setTimeout(() => inputRef.current?.focus(), 50);
  }, []);

  const handleCopy = useCallback(() => {
    if (!answerText) return;
    navigator.clipboard.writeText(answerText).then(() => {
      setCopied(true);
      showToast("Copied to clipboard");
      setTimeout(() => setCopied(false), 2000);
    });
  }, [answerText, showToast]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      handleSubmit();
    } else if (e.key === "Escape") {
      e.preventDefault();
      if (inputVal.trim()) {
        setInputVal("");
      } else {
        onSwitchToLauncher();
      }
    } else if (e.key === "Backspace" && inputVal === "") {
      e.preventDefault();
      onSwitchToLauncher();
    }
  };

  return (
    <div className={`mo-wrapper ${state !== "idle" ? "mo-wrapper--active" : ""}`}>
      {/* ── Mode Switcher Badge at Top ── */}
      <div className="mo-top-bar">
        <button
          className="mo-back-btn"
          onClick={onSwitchToLauncher}
          title="Return to Quick Launcher"
        >
          <span className="mo-back-icon">←</span>
          <span className="mo-back-label">Quick Launcher</span>
        </button>

        <div className="mo-brand-chip">
          <span className="mo-sparkle-glyph">✦</span>
          <span>OMEGA AI</span>
        </div>
      </div>

      {/* ── 1. IDLE STATE: Unified Sleek Command Pill ── */}
      {state === "idle" && (
        <div className="mo-idle-stage">
          <HandoffBeam
            phase="idle"
            radius={44}
            reach={13}
            intensity={0.76}
            palette="ember"
            className="omega-search-pill"
          >
            <div className="omega-search-row">
              <div className="omega-input-wrap">
                <input
                  ref={inputRef}
                  className="omega-search-input"
                  value={inputVal}
                  onChange={(e) => setInputVal(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Ask anything"
                  spellCheck={false}
                  autoFocus
                />
              </div>

              {inputVal.trim() !== "" && (
                <button
                  type="button"
                  className="omega-clear-btn"
                  onClick={() => {
                    setInputVal("");
                    inputRef.current?.focus();
                  }}
                  title="Clear prompt"
                >
                  ✕
                </button>
              )}

              <button
                type="button"
                className={`omega-circle-btn omega-circle-btn--send ${inputVal.trim() ? "omega-circle-btn--send-active" : ""}`}
                onClick={() => handleSubmit()}
                disabled={!inputVal.trim()}
                title="Send to Omega AI (Enter)"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="12" y1="19" x2="12" y2="5" />
                  <polyline points="5 12 12 5 19 12" />
                </svg>
              </button>
            </div>
          </HandoffBeam>

          {/* Quick operations prompt pills */}
          <div className="mo-suggestions-wrap">
            <div className="mo-suggestions-label">Quick Operations</div>
            <div className="mo-suggestion-pills">
              {AI_SUGGESTIONS.map((sug) => (
                <button
                  key={sug}
                  className="mo-sug-pill"
                  onClick={() => {
                    setInputVal(sug);
                    handleSubmit(sug);
                  }}
                >
                  <span className="mo-sug-icon">⚡</span>
                  {sug}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── 2. MORPHING & THINKING STATE: Animated 3D Dotted Sphere ── */}
      {(state === "morphing-to-orb" || state === "thinking") && (
        <div className="mo-thinking-stage">
          <div className="mo-query-banner">
            <span className="mo-query-sparkle">✦</span>
            <span className="mo-query-text">{activeQuery}</span>
          </div>

          <div className="mo-orb-container">
            <div className="mo-orb-halo" />
            <DottedOrbCanvas isThinking={state === "thinking"} />
          </div>

          <div className="mo-status-indicator">
            <span className="mo-status-dot" />
            <span className="mo-status-label" key={statusIndex}>
              {STATUS_LABELS[statusIndex]}...
            </span>
          </div>
        </div>
      )}

      {/* ── 3. ANSWER CARD STATE: Liquid Glass Response Card ── */}
      {(state === "morphing-to-card" || state === "card") && (
        <div className="mo-card-stage">
          <div className="mo-answer-card">
            {/* Header: Query & Tags */}
            <div className="mo-card-header">
              <div className="mo-card-query">
                <span className="mo-card-query-icon">✦</span>
                <span className="mo-card-query-text">{activeQuery}</span>
              </div>
              <div className="mo-card-tags">
                <span className="mo-model-tag">
                  <span className={`mo-model-dot ${backendUp ? "mo-model-dot--ok" : "mo-model-dot--down"}`} />
                  {backendUp ? "Ollama Local" : "Offline"}
                </span>
              </div>
            </div>

            {/* Body: Word-by-word reveal or Plan Steps */}
            <div className="mo-card-body">
              {errorMsg ? (
                <div className="mo-error-box">
                  <div className="mo-error-title">⚠ Execution Notice</div>
                  <div className="mo-error-msg">{errorMsg}</div>
                </div>
              ) : plan ? (
                <div className="mo-plan-view">
                  <div className="mo-plan-heading">
                    <span>{planTitle || plan.intent.replace(/_/g, " ")}</span>
                    <span className={`mo-risk-chip ${plan.steps.length === 0 ? "mo-risk-chip--safe" : "mo-risk-chip--confirm"}`}>
                      {planOutcomes.length > 0
                        ? (planAllOk ? "Completed" : "Finished with issues")
                        : "Action confirmation"}
                    </span>
                  </div>

                  <div className="mo-plan-steps">
                    {plan.steps.map((s, i) => {
                      const outcome = planOutcomes[i];
                      return (
                        <div className="mo-plan-step" key={i}>
                          <div className="mo-step-idx">{i + 1}</div>
                          <div className="mo-step-desc">
                            <div className="mo-step-title">{s.describe || s.tool}</div>
                            {outcome?.message && (
                              <div className="mo-step-sub">{outcome.message}</div>
                            )}
                          </div>
                          <div className={`mo-step-badge ${
                            !outcome ? "mo-step-badge--pending"
                              : outcome.status === "executed" ? "mo-step-badge--ok"
                              : "mo-step-badge--fail"
                          }`}>
                            {!outcome ? "…" : outcome.status === "executed" ? "✓" : "✗"}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="mo-plan-actions">
                    <button className="mo-btn mo-btn--ghost" onClick={handleNewQuestion}>
                      Cancel
                    </button>
                    {planOutcomes.length === 0 ? (
                      <button
                        className="mo-btn mo-btn--primary"
                        onClick={handleRunConfirmedPlan}
                        disabled={planRunning}
                      >
                        {planRunning ? "Running..." : "Run Plan"}
                      </button>
                    ) : (
                      <button className="mo-btn mo-btn--primary" onClick={onClose}>
                        Done
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <WordReveal text={answerText} isStreaming={isStreaming} />
              )}
            </div>

            {/* Footer Actions: New Question & Copy */}
            <div className="mo-card-footer">
              <button
                className="mo-footer-btn mo-footer-btn--new"
                onClick={handleNewQuestion}
                title="Ask another question"
              >
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                <span>New Question</span>
              </button>

              <div className="mo-footer-spacer" />

              {answerText && !plan && (
                <button
                  className="mo-footer-btn"
                  onClick={handleCopy}
                  title="Copy response to clipboard"
                >
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                  </svg>
                  <span>{copied ? "Copied!" : "Copy"}</span>
                </button>
              )}

              <button
                className="mo-footer-btn mo-footer-btn--ghost"
                onClick={onSwitchToLauncher}
                title="Return to Quick Launcher"
              >
                <span>Esc</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ───────────────────────────────────────────────────────────────────────
// Dotted 3D Animated AI Sphere (Canvas)
// ───────────────────────────────────────────────────────────────────────
function DottedOrbCanvas({ isThinking }: { isThinking: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId: number;
    let t = 0;

    // Generate points on sphere using Fibonacci sphere algorithm
    const numPoints = 210;
    const points: Array<{ x: number; y: number; z: number; baseR: number }> = [];
    const goldenRatio = (1 + Math.sqrt(5)) / 2;

    for (let i = 0; i < numPoints; i++) {
      const theta = (2 * Math.PI * i) / goldenRatio;
      const y = 1 - (i / (numPoints - 1)) * 2; // -1 to 1
      const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
      const x = Math.cos(theta) * radiusAtY;
      const z = Math.sin(theta) * radiusAtY;
      points.push({ x, y, z, baseR: 1.1 + (i % 3) * 0.4 });
    }

    const sphereRadius = 46;
    const width = canvas.width;
    const height = canvas.height;
    const cx = width / 2;
    const cy = height / 2;
    const fov = 220;

    const render = () => {
      t += 0.024;
      ctx.clearRect(0, 0, width, height);

      // Core radial glow
      const pulse = 1 + Math.sin(t * 2.5) * 0.09;
      const glowGrad = ctx.createRadialGradient(cx, cy, 2, cx, cy, sphereRadius * 1.15 * pulse);
      glowGrad.addColorStop(0, "rgba(168, 85, 247, 0.45)");
      glowGrad.addColorStop(0.35, "rgba(125, 140, 255, 0.28)");
      glowGrad.addColorStop(0.75, "rgba(59, 130, 246, 0.12)");
      glowGrad.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = glowGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, sphereRadius * 1.15 * pulse, 0, Math.PI * 2);
      ctx.fill();

      // Rotation angles
      const rotY = t * 0.85;
      const rotX = Math.sin(t * 0.45) * 0.35 + 0.15;
      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);

      // Projected points
      const projected: Array<{ px: number; py: number; pz: number; r: number; alpha: number }> = [];

      for (let i = 0; i < points.length; i++) {
        const pt = points[i];
        // Breathing wave perturbation
        const wave = Math.sin(t * 3.2 + pt.y * 3.5) * 0.05;
        const rCurrent = sphereRadius * (1 + wave);

        const x0 = pt.x * rCurrent;
        const y0 = pt.y * rCurrent;
        const z0 = pt.z * rCurrent;

        // Rotate Y
        const x1 = x0 * cosY - z0 * sinY;
        const z1 = z0 * cosY + x0 * sinY;

        // Rotate X
        const y2 = y0 * cosX - z1 * sinX;
        const z2 = z1 * cosX + y0 * sinX;

        // Perspective projection
        const scale = fov / (fov + z2);
        const px = cx + x1 * scale;
        const py = cy + y2 * scale;
        const depthNorm = (z2 + sphereRadius) / (2 * sphereRadius); // 0 (back) to 1 (front)
        const alpha = Math.max(0.12, Math.min(0.96, depthNorm * 0.88 + 0.1));
        const r = pt.baseR * scale * (0.75 + depthNorm * 0.65);

        projected.push({ px, py, pz: z2, r, alpha });
      }

      // Sort by depth (back to front)
      projected.sort((a, b) => a.pz - b.pz);

      // Draw subtle connecting filaments between close front-facing points
      for (let i = 0; i < projected.length; i++) {
        const p1 = projected[i];
        if (p1.pz < -8) continue;
        for (let j = i + 1; j < Math.min(i + 5, projected.length); j++) {
          const p2 = projected[j];
          const dx = p1.px - p2.px;
          const dy = p1.py - p2.py;
          const distSq = dx * dx + dy * dy;
          if (distSq < 280) {
            const dist = Math.sqrt(distSq);
            const lineAlpha = (1 - dist / 16.7) * 0.14 * p1.alpha;
            ctx.strokeStyle = `rgba(236, 92, 19, ${lineAlpha})`;
            ctx.lineWidth = 0.55;
            ctx.beginPath();
            ctx.moveTo(p1.px, p1.py);
            ctx.lineTo(p2.px, p2.py);
            ctx.stroke();
          }
        }
      }

      // Draw particle dots
      for (const p of projected) {
        ctx.beginPath();
        ctx.arc(p.px, p.py, Math.max(0.5, p.r), 0, Math.PI * 2);
        if (p.alpha > 0.65) {
          ctx.fillStyle = `rgba(255, 235, 220, ${p.alpha})`;
        } else {
          ctx.fillStyle = `rgba(255, 122, 46, ${p.alpha})`;
        }
        ctx.fill();
      }

      animId = requestAnimationFrame(render);
    };

    render();
    return () => cancelAnimationFrame(animId);
  }, [isThinking]);

  return (
    <canvas
      ref={canvasRef}
      width={136}
      height={136}
      className="mo-canvas-orb"
    />
  );
}

// ───────────────────────────────────────────────────────────────────────
// Word-by-word reveal for 21st.dev style fluid animation
// ───────────────────────────────────────────────────────────────────────
function WordReveal({ text, isStreaming }: { text: string; isStreaming: boolean }) {
  const tokens = useMemo(() => {
    if (!text) return [];
    // Split into words while retaining whitespace and punctuation
    return text.split(/(\s+)/);
  }, [text]);

  return (
    <div className="mo-answer-text">
      {tokens.map((token, i) => {
        if (/^\s+$/.test(token)) {
          return <span key={i}>{token}</span>;
        }
        return (
          <span
            key={i}
            className="mo-word"
            style={{
              animationDelay: `${Math.min(i * 16, 900)}ms`,
            }}
          >
            {token}
          </span>
        );
      })}
      {isStreaming && <span className="caret" />}
    </div>
  );
}
