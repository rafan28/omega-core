import {
  useEffect,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { cn } from "./handoff-beam-utils/utils";
import { BJORK_PALETTE, type BjorkTone } from "./handoff-beam-utils/palette";
import { useBjorkTone } from "./handoff-beam-utils/tone";
import { useVisibleLoop } from "./handoff-beam-utils/loop";
import { useElementSize } from "./handoff-beam-utils/canvas";
import { stepSpring, type SpringConfig, type SpringState } from "./handoff-beam-utils/spring";
import { valueNoise1D } from "./handoff-beam-utils/random";
import { LiveRegion } from "./handoff-beam-utils/a11y";
import { useReducedMotion } from "./handoff-beam-utils/motion";

export type BeamPhase = "idle" | "listening" | "thinking" | "speaking";
export type BeamLevel = number | (() => number | [number, number, number]);

export interface HandoffBeamProps {
  phase: BeamPhase;
  level?: BeamLevel;
  analyser?: AnalyserNode | null;
  children?: ReactNode;
  /** Corner radius of the host pill container (e.g. 40 for an 80px pill). */
  radius?: number; // 40
  /** Reach kept for prop backward compatibility. */
  reach?: number;
  intensity?: number; // 1
  /** "omega", "ember", "emerald", "green", "mono", or custom colors. */
  palette?: "omega" | "ember" | "emerald" | "green" | "mono" | string[];
  gatherOffset?: number; // 0.5
  heldLevel?: number; // 0.45
  attack?: number; // 70 ms
  release?: number; // 260 ms
  threshold?: number; // 0.06
  sensitivity?: number; // 1.4
  phaseLabels?: Partial<Record<BeamPhase, string>>;
  tone?: BjorkTone;
  attract?: boolean;
  className?: string;
}

const DEFAULT_LABELS: Record<BeamPhase, string> = {
  idle: "Idle",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};

const PHASE_INDEX: Record<BeamPhase, number> = { idle: 0, listening: 1, thinking: 2, speaking: 3 };

// Every phase is a weight. All four glide on the same critically damped spring.
const MORPH: SpringConfig = { stiffness: 64, damping: 16, mass: 1 };

const BRIGHT = [0.52, 0.68, 0.92, 0.72];
const BRIGHT_GAIN = [0, 0.45, 0, 0.35];

const NUM_WAVE_SAMPLES = 160; // Smooth resolution around closed perimeter
const SHIMMER_S = 1.4; // seconds for one pass of the thinking shimmer
const IDLE_BREATH_HZ = 0.22;
const DPR_CAP = 2;
const STATIC_CLOCK = 0.8;
const STATIC_RAW: [number, number, number] = [0.6, 0.45, 0.3];

// Raised cosine in cycles: 0 to 1, crest at whole numbers
function bump(p: number): number {
  return 0.5 + 0.5 * Math.cos(2 * Math.PI * p);
}

// Attract schedule for demo modes
const ATTRACT_SEGMENTS: Array<{ phase: BeamPhase; until: number }> = [
  { phase: "listening", until: 3 },
  { phase: "thinking", until: 5 },
  { phase: "speaking", until: 8 },
  { phase: "idle", until: 9.5 },
];
const ATTRACT_PERIOD = 9.5;

const subscribeNoop = () => () => { };
const getMounted = () => true;
const getServerMounted = () => false;

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function hexToRgbArr(hex: string): [number, number, number] {
  let h = hex.trim().replace("#", "");
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
  const n = parseInt(h.slice(0, 6), 16);
  const ok = Number.isFinite(n);
  return ok ? [(n >> 16) & 255, (n >> 8) & 255, n & 255] : [236, 92, 19];
}

interface PaletteColors {
  key: string;
  core: [number, number, number];
  edge: [number, number, number];
  hair: [number, number, number];
  glow: number;
  gain: number;
}

function resolvePaletteColors(
  palette: HandoffBeamProps["palette"] = "omega",
  tone: BjorkTone
): PaletteColors {
  const dark = tone === "dark";

  if (palette === "ember") {
    // Universal Search: flame orange accent
    return {
      key: "ember",
      core: [236, 92, 19],    // #ec5c13
      edge: [220, 74, 12],    // #dc4a0c
      hair: [255, 185, 115],  // #ffb973
      glow: dark ? 1.0 : 0.75,
      gain: dark ? 1.0 : 1.4,
    };
  }

  if (palette === "emerald" || palette === "green") {
    // Google Search: luminous emerald green
    return {
      key: "emerald",
      core: [16, 185, 129],   // #10b981
      edge: [5, 150, 105],    // #059669
      hair: [134, 239, 172],  // #86efac
      glow: dark ? 0.95 : 0.75,
      gain: dark ? 1.0 : 1.4,
    };
  }

  if (palette === "mono") {
    const t = hexToRgbArr(BJORK_PALETTE[tone].text);
    return {
      key: "mono",
      core: t,
      edge: t,
      hair: t,
      glow: dark ? 0.8 : 0.45,
      gain: dark ? 1.0 : 1.2,
    };
  }

  // Default: Omega theme (Indigo-Lavender, Sky Cyan)
  return {
    key: "omega",
    core: [125, 140, 255],   // #7d8cff
    edge: [99, 102, 241],    // #6366f1
    hair: [192, 132, 252],   // #c084fc
    glow: dark ? 0.95 : 0.7,
    gain: dark ? 1.05 : 1.4,
  };
}

interface Point {
  x: number;
  y: number;
}

/**
 * Calculates (x, y) baseline position and inward unit normal along the exact rounded rectangle perimeter.
 * Guarantees C^1 continuity across all 8 segments with zero corner gaps.
 */
function getPerimeterPointAndNormal(
  s: number,
  w: number,
  h: number,
  r: number,
  outPt: Point,
  outNorm: Point
): void {
  const x0 = 0.5;
  const y0 = 0.5;
  const weff = Math.max(1, w - 1.0);
  const heff = Math.max(1, h - 1.0);
  const maxR = Math.min(weff / 2, heff / 2);
  const reff = Math.max(0, Math.min(r - 0.5, maxR));

  const ltop = Math.max(0, weff - 2 * reff);
  const lvert = Math.max(0, heff - 2 * reff);
  const larc = 0.5 * Math.PI * reff;
  const p = 2 * ltop + 2 * lvert + 4 * larc;

  if (p <= 0) {
    outPt.x = x0;
    outPt.y = y0;
    outNorm.x = 0;
    outNorm.y = 1;
    return;
  }

  s = ((s % p) + p) % p;

  // 1. Top straight edge (left to right)
  const s1 = ltop;
  if (s < s1) {
    outPt.x = x0 + reff + s;
    outPt.y = y0;
    outNorm.x = 0;
    outNorm.y = 1;
    return;
  }

  // 2. Top-right corner arc (-PI/2 to 0)
  const s2 = s1 + larc;
  if (s < s2) {
    const th = -0.5 * Math.PI + (s - s1) / (reff || 1);
    const cosTh = Math.cos(th);
    const sinTh = Math.sin(th);
    outPt.x = x0 + weff - reff + reff * cosTh;
    outPt.y = y0 + reff + reff * sinTh;
    outNorm.x = -cosTh;
    outNorm.y = -sinTh;
    return;
  }

  // 3. Right vertical edge (top to bottom)
  const s3 = s2 + lvert;
  if (s < s3) {
    outPt.x = x0 + weff;
    outPt.y = y0 + reff + (s - s2);
    outNorm.x = -1;
    outNorm.y = 0;
    return;
  }

  // 4. Bottom-right corner arc (0 to PI/2)
  const s4 = s3 + larc;
  if (s < s4) {
    const th = (s - s3) / (reff || 1);
    const cosTh = Math.cos(th);
    const sinTh = Math.sin(th);
    outPt.x = x0 + weff - reff + reff * cosTh;
    outPt.y = y0 + heff - reff + reff * sinTh;
    outNorm.x = -cosTh;
    outNorm.y = -sinTh;
    return;
  }

  // 5. Bottom straight edge (right to left)
  const s5 = s4 + ltop;
  if (s < s5) {
    outPt.x = x0 + weff - reff - (s - s4);
    outPt.y = y0 + heff;
    outNorm.x = 0;
    outNorm.y = -1;
    return;
  }

  // 6. Bottom-left corner arc (PI/2 to PI)
  const s6 = s5 + larc;
  if (s < s6) {
    const th = 0.5 * Math.PI + (s - s5) / (reff || 1);
    const cosTh = Math.cos(th);
    const sinTh = Math.sin(th);
    outPt.x = x0 + reff + reff * cosTh;
    outPt.y = y0 + heff - reff + reff * sinTh;
    outNorm.x = -cosTh;
    outNorm.y = -sinTh;
    return;
  }

  // 7. Left vertical edge (bottom to top)
  const s7 = s6 + lvert;
  if (s < s7) {
    outPt.x = x0;
    outPt.y = y0 + heff - reff - (s - s6);
    outNorm.x = 1;
    outNorm.y = 0;
    return;
  }

  // 8. Top-left corner arc (PI to 3*PI/2)
  const th = Math.PI + (s - s7) / (reff || 1);
  const cosTh = Math.cos(th);
  const sinTh = Math.sin(th);
  outPt.x = x0 + reff + reff * cosTh;
  outPt.y = y0 + reff + reff * sinTh;
  outNorm.x = -cosTh;
  outNorm.y = -sinTh;
}

function getPerimeterLength(w: number, h: number, r: number): number {
  const weff = Math.max(1, w - 1.0);
  const heff = Math.max(1, h - 1.0);
  const maxR = Math.min(weff / 2, heff / 2);
  const reff = Math.max(0, Math.min(r - 0.5, maxR));
  const ltop = Math.max(0, weff - 2 * reff);
  const lvert = Math.max(0, heff - 2 * reff);
  const larc = 0.5 * Math.PI * reff;
  return 2 * ltop + 2 * lvert + 4 * larc;
}

interface Engine {
  w: [SpringState, SpringState, SpringState, SpringState];
  env: Float32Array;
  lvl: Float32Array;
  raw: [number, number, number];
  clock: number;
  now: number;
  inputAt: number;
  attractT: number;
  shimmerT: number;
  lastPhase: BeamPhase | null;
  currCore: Float32Array; // [r, g, b]
  currEdge: Float32Array; // [r, g, b]
  currHair: Float32Array; // [r, g, b]
  initializedColors: boolean;
  voiceListen: () => [number, number, number];
  voiceSpeak: () => [number, number, number];
  analyserNode: AnalyserNode | null;
  buf: Uint8Array | null;
  bins: Int32Array;
  // Pre-allocated coordinate buffers for 160 perimeter samples
  samplePtsX: Float32Array;
  samplePtsY: Float32Array;
  sampleNormX: Float32Array;
  sampleNormY: Float32Array;
  sampleDisp: Float32Array;
  sampleAlpha: Float32Array;
}

interface Latest {
  phase: BeamPhase;
  level: BeamLevel | undefined;
  analyser: AnalyserNode | null;
  attract: boolean;
  reduce: boolean;
  palette: PaletteColors;
  intensity: number;
  radius: number;
  heldLevel: number;
  attack: number;
  release: number;
  threshold: number;
  sensitivity: number;
  cssW: number;
  cssH: number;
}

function createEngine(phase: BeamPhase): Engine {
  const k = PHASE_INDEX[phase];
  const spring = (i: number): SpringState => ({ x: i === k ? 1 : 0, v: 0 });
  const M = NUM_WAVE_SAMPLES;
  return {
    w: [spring(0), spring(1), spring(2), spring(3)],
    env: new Float32Array(3),
    lvl: new Float32Array(3),
    raw: [0, 0, 0],
    clock: 0,
    now: 0,
    inputAt: Number.NEGATIVE_INFINITY,
    attractT: 0,
    shimmerT: 0,
    lastPhase: null,
    currCore: new Float32Array([236, 92, 19]),
    currEdge: new Float32Array([220, 74, 12]),
    currHair: new Float32Array([255, 185, 115]),
    initializedColors: false,
    voiceListen: createSimulatedVoice(11),
    voiceSpeak: createSimulatedVoice(29),
    analyserNode: null,
    buf: null,
    bins: new Int32Array(6),
    samplePtsX: new Float32Array(M),
    samplePtsY: new Float32Array(M),
    sampleNormX: new Float32Array(M),
    sampleNormY: new Float32Array(M),
    sampleDisp: new Float32Array(M),
    sampleAlpha: new Float32Array(M),
  };
}

function readLevel(e: Engine, level: BeamLevel | undefined) {
  const s = level === undefined ? 0 : typeof level === "function" ? level() : level;
  if (Array.isArray(s)) {
    e.raw[0] = s[0] ?? 0;
    e.raw[1] = s[1] ?? 0;
    e.raw[2] = s[2] ?? 0;
  } else {
    e.raw[0] = s;
    e.raw[1] = s * 0.8;
    e.raw[2] = s * 0.6;
  }
}

function readAnalyser(e: Engine, node: AnalyserNode) {
  if (e.analyserNode !== node) {
    e.analyserNode = node;
    e.buf = new Uint8Array(node.frequencyBinCount);
    const binHz = node.context.sampleRate / node.fftSize;
    const maxBin = node.frequencyBinCount - 1;
    const range = (lo: number, hi: number) => {
      const a = Math.min(maxBin, Math.max(1, Math.ceil(lo / binHz)));
      const b = Math.min(maxBin + 1, Math.max(a + 1, Math.floor(hi / binHz)));
      return [a, b];
    };
    const [l0, l1] = range(80, 300);
    const [m0, m1] = range(300, 2000);
    const [h0, h1] = range(2000, 6000);
    e.bins.set([l0, l1, m0, m1, h0, h1]);
  }
  const buf = e.buf;
  if (!buf) return;
  node.getByteFrequencyData(buf as any);
  for (let b = 0; b < 3; b++) {
    const lo = e.bins[b * 2];
    const hi = e.bins[b * 2 + 1];
    let sum = 0;
    for (let k = lo; k < hi; k++) sum += buf[k];
    e.raw[b] = hi > lo ? sum / (hi - lo) / 255 : 0;
  }
}

/**
 * HandoffBeam renders the genuine 21st.dev HandoffBeam wave effect continuously surrounding
 * the entire rounded rectangular border (Top, Right, Bottom, Left).
 *
 * It features:
 * - Characteristic flowing multi-harmonic wave appearance with organic movement, depth, and breathing glow.
 * - Fluid undulating crests and variable ribbon thickness around all four sides and rounded corners.
 * - Universal Search: Ember Orange wave (#ec5c13).
 * - Google Search: Emerald Green wave (#10b981).
 * - Seamless exponential color cross-fade when switching search modes without resetting the wave track.
 * - Live audio reactivity to microphone speech and thinking shimmer pass.
 * - Absolute positioning so internal inputs and buttons remain perfectly centered without layout shift.
 */
export function HandoffBeam({
  phase,
  level,
  analyser = null,
  children,
  radius = 40,
  intensity = 0.95,
  palette = "omega",
  heldLevel = 0.45,
  attack = 70,
  release = 260,
  threshold = 0.06,
  sensitivity = 1.4,
  phaseLabels,
  tone,
  attract = false,
  className,
}: HandoffBeamProps) {
  const resolvedTone = useBjorkTone(tone);
  const reducedPref = useReducedMotion();
  const mounted = useSyncExternalStore(subscribeNoop, getMounted, getServerMounted);
  const reduce = mounted && reducedPref === true;

  const rootRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const size = useElementSize(rootRef);
  const engineRef = useRef<Engine | null>(null);

  const paletteColors = resolvePaletteColors(palette, resolvedTone);
  const labels = { ...DEFAULT_LABELS, ...phaseLabels };

  const getEngine = (): Engine => {
    if (!engineRef.current) engineRef.current = createEngine(latest.current?.phase ?? phase);
    return engineRef.current;
  };

  const latest = useRef<Latest | null>(null);
  useEffect(() => {
    latest.current = {
      phase,
      level,
      analyser,
      attract,
      reduce,
      palette: paletteColors,
      intensity,
      radius,
      heldLevel,
      attack,
      release,
      threshold,
      sensitivity,
      cssW: size.width,
      cssH: size.height,
    };
  });

  const ptTemp = useRef<Point>({ x: 0, y: 0 });
  const normTemp = useRef<Point>({ x: 0, y: 0 });

  const frame = (dtIn: number) => {
    const L = latest.current;
    const canvas = canvasRef.current;
    if (!L || !canvas) return;
    const e = getEngine();
    const dt = L.reduce ? 0 : dtIn;
    e.clock += dt;
    e.now += dtIn;
    const t = L.reduce ? STATIC_CLOCK : e.clock;

    const cssW = L.cssW || 620;
    const cssH = L.cssH || 80;
    if (cssW <= 0 || cssH <= 0) return;

    const inputActive = e.now >= e.inputAt && e.now - e.inputAt < 4;
    let phaseNow: BeamPhase = L.phase;
    let levelSource: BeamLevel | undefined = L.level;
    let analyserNode: AnalyserNode | null = L.analyser;

    if (L.attract && !inputActive) {
      if (L.reduce) {
        phaseNow = "listening";
      } else {
        e.attractT = (e.attractT + dt) % ATTRACT_PERIOD;
        let seg = ATTRACT_SEGMENTS[0];
        for (let k = 0; k < ATTRACT_SEGMENTS.length; k++) {
          if (e.attractT < ATTRACT_SEGMENTS[k].until) {
            seg = ATTRACT_SEGMENTS[k];
            break;
          }
        }
        phaseNow = seg.phase;
        levelSource = seg.phase === "speaking" ? e.voiceSpeak : e.voiceListen;
      }
      analyserNode = null;
    }

    if (phaseNow === "thinking" && e.lastPhase !== "thinking") e.shimmerT = 0;
    e.lastPhase = phaseNow;

    // Phase weights morphing via critically damped spring
    const target = PHASE_INDEX[phaseNow];
    for (let k = 0; k < 4; k++) {
      const s = e.w[k];
      if (L.reduce) {
        s.x = k === target ? 1 : 0;
        s.v = 0;
      } else {
        stepSpring(s, k === target ? 1 : 0, MORPH, dt);
      }
    }
    const wI = clamp01(e.w[0].x);
    const wL = clamp01(e.w[1].x);
    const wT = clamp01(e.w[2].x);
    const wS = clamp01(e.w[3].x);

    // Audio reactivity / voice levels
    if (L.reduce && !analyserNode) {
      e.raw[0] = STATIC_RAW[0];
      e.raw[1] = STATIC_RAW[1];
      e.raw[2] = STATIC_RAW[2];
    } else if (analyserNode) {
      readAnalyser(e, analyserNode);
    } else {
      readLevel(e, levelSource);
    }

    const smoothTau = 0.07 + 0.2 * wS;
    for (let b = 0; b < 3; b++) {
      const r = e.raw[b] < L.threshold ? 0 : clamp01(e.raw[b] * L.sensitivity);
      if (L.reduce) {
        e.env[b] = r;
        e.lvl[b] = r;
      } else {
        const tau = Math.max(1, r > e.env[b] ? L.attack : L.release) / 1000;
        e.env[b] += (r - e.env[b]) * (1 - Math.exp(-dtIn / tau));
        e.lvl[b] += (e.env[b] - e.lvl[b]) * (1 - Math.exp(-dtIn / smoothTau));
      }
    }
    const low = e.lvl[0];
    const mid = e.lvl[1];
    const high = e.lvl[2];
    const energy = clamp01(low * 0.5 + mid * 0.3 + high * 0.2);

    if (!L.reduce) e.shimmerT += dt * (0.4 + 0.6 * wT);
    const breath = L.reduce ? 0 : Math.sin(2 * Math.PI * IDLE_BREATH_HZ * t);

    // Brightness computation from phase states (completely static while idle)
    const bright =
      wI * BRIGHT[0] +
      wL * (BRIGHT[1] + BRIGHT_GAIN[1] * energy) +
      wT * BRIGHT[2] +
      wS * (BRIGHT[3] + BRIGHT_GAIN[3] * energy);

    // Smooth color cross-fade without resetting animation track
    const targetColors = L.palette;
    const lerpFactor = L.reduce ? 1 : 1 - Math.exp(-dtIn / 0.18);
    if (!e.initializedColors) {
      e.currCore.set(targetColors.core);
      e.currEdge.set(targetColors.edge);
      e.currHair.set(targetColors.hair);
      e.initializedColors = true;
    } else {
      for (let c = 0; c < 3; c++) {
        e.currCore[c] += (targetColors.core[c] - e.currCore[c]) * lerpFactor;
        e.currEdge[c] += (targetColors.edge[c] - e.currEdge[c]) * lerpFactor;
        e.currHair[c] += (targetColors.hair[c] - e.currHair[c]) * lerpFactor;
      }
    }

    const coreR = Math.round(e.currCore[0]);
    const coreG = Math.round(e.currCore[1]);
    const coreB = Math.round(e.currCore[2]);

    const edgeR = Math.round(e.currEdge[0]);
    const edgeG = Math.round(e.currEdge[1]);
    const edgeB = Math.round(e.currEdge[2]);

    const hairR = Math.round(e.currHair[0]);
    const hairG = Math.round(e.currHair[1]);
    const hairB = Math.round(e.currHair[2]);

    const glow = targetColors.glow;

    // Prepare canvas dimensions & transform
    const dpr = Math.min(typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1, DPR_CAP);
    const bw = Math.max(1, Math.round(cssW * dpr));
    const bh = Math.max(1, Math.round(cssH * dpr));
    if (canvas.width !== bw) canvas.width = bw;
    if (canvas.height !== bh) canvas.height = bh;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.setTransform(bw / cssW, 0, 0, bh / cssH, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    // Perimeter path geometry
    const perimeter = getPerimeterLength(cssW, cssH, L.radius);
    if (perimeter <= 0) return;

    const M = NUM_WAVE_SAMPLES;
    const pX = e.samplePtsX;
    const pY = e.samplePtsY;
    const nX = e.sampleNormX;
    const nY = e.sampleNormY;
    const dArr = e.sampleDisp;
    const aArr = e.sampleAlpha;

    const pt = ptTemp.current;
    const norm = normTemp.current;

    // 1. Calculate static perimeter coordinates (zero wave displacement)
    for (let i = 0; i < M; i++) {
      const u = i / M;
      const s = u * perimeter;
      getPerimeterPointAndNormal(s, cssW, cssH, L.radius, pt, norm);

      pX[i] = pt.x;
      pY[i] = pt.y;
      nX[i] = norm.x;
      nY[i] = norm.y;
      dArr[i] = 0;
      aArr[i] = 1;
    }

    // 2. Render clean, continuous, subtle accent outline around entire perimeter:
    // Pass 1: Subtle soft ambient outer glow (gentle halo, not a neon tube)
    // Pass 2: Clean continuous 1-2px accent highlight
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    // Build the closed continuous rounded rectangle perimeter path
    ctx.beginPath();
    ctx.moveTo(pX[0], pY[0]);
    for (let i = 1; i < M; i++) {
      ctx.lineTo(pX[i], pY[i]);
    }
    ctx.closePath();

    // Pass 1: Subtle soft ambient outer glow
    ctx.lineWidth = 3.2;
    ctx.strokeStyle = `rgba(${coreR}, ${coreG}, ${coreB}, ${0.14 * glow})`;
    ctx.stroke();

    // Pass 2: Clean, continuous 1.2px accent outline
    ctx.lineWidth = 1.2;
    const intensityFactor = clamp01(bright / BRIGHT[0]);
    ctx.strokeStyle = `rgba(${coreR}, ${coreG}, ${coreB}, ${0.72 * glow * intensityFactor})`;
    ctx.stroke();

    // Pause the rAF loop once static idle phase and color transitions have settled
    const settled =
      phaseNow === "idle" &&
      !L.attract &&
      Math.abs(e.w[0].x - 1) < 1e-3 &&
      Math.abs(e.w[0].v) < 1e-3 &&
      Math.abs(e.w[1].x) < 1e-3 &&
      Math.abs(e.w[2].x) < 1e-3 &&
      Math.abs(e.w[3].x) < 1e-3 &&
      Math.abs(e.currCore[0] - targetColors.core[0]) < 0.25 &&
      Math.abs(e.currCore[1] - targetColors.core[1]) < 0.25 &&
      Math.abs(e.currCore[2] - targetColors.core[2]) < 0.25 &&
      Math.abs(e.currEdge[0] - targetColors.edge[0]) < 0.25 &&
      Math.abs(e.currEdge[1] - targetColors.edge[1]) < 0.25 &&
      Math.abs(e.currEdge[2] - targetColors.edge[2]) < 0.25 &&
      Math.abs(e.currHair[0] - targetColors.hair[0]) < 0.25 &&
      Math.abs(e.currHair[1] - targetColors.hair[1]) < 0.25 &&
      Math.abs(e.currHair[2] - targetColors.hair[2]) < 0.25;

    if (settled) {
      return false;
    }
  };

  const { wake } = useVisibleLoop(rootRef, frame, {
    fpsCap: reduce ? 10 : 0,
  });

  useEffect(() => {
    wake();
  }, [phase, attract, palette, tone, analyser, size.width, size.height, intensity, reduce, radius, wake]);

  const noteInput = () => {
    const e = getEngine();
    e.inputAt = e.now;
    wake();
  };

  return (
    <div
      ref={rootRef}
      data-phase={phase}
      onPointerDown={noteInput}
      onPointerMove={noteInput}
      onKeyDown={noteInput}
      className={className}
      style={{
        borderRadius: radius,
        position: "relative",
        overflow: "hidden",
      }}
    >
      {children}
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        className="omega-beam-canvas"
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          width: "100%",
          height: "100%",
          pointerEvents: "none",
          zIndex: 1,
        }}
      />
      <LiveRegion message={labels[phase]} />
    </div>
  );
}

export function createSimulatedVoice(seed: number): () => [number, number, number] {
  const phrase = valueNoise1D(seed);
  const pitch = valueNoise1D(seed + 53);
  const out: [number, number, number] = [0, 0, 0];
  let t0 = -1;
  return () => {
    const now = typeof performance !== "undefined" ? performance.now() : 0;
    if (t0 < 0) t0 = now;
    const x = (now - t0) / 1000;
    const carrier = 0.5 + 0.5 * Math.sin(2 * Math.PI * 3.1 * x + 1.7 * pitch(x * 0.6));
    const speaking = clamp01(phrase(x * 0.7) * 2);
    const env = clamp01(carrier * carrier * speaking);
    out[0] = clamp01(env * (0.9 + 0.1 * pitch(x * 1.9)));
    out[1] = clamp01(env * (0.7 + 0.2 * pitch(x * 2.6)));
    out[2] = clamp01(env * (0.45 + 0.2 * pitch(x * 3.4)));
    return out;
  };
}
