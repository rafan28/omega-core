import { useState, useEffect, useSyncExternalStore } from "react";
import type { BjorkTone } from "./palette";

const subscribeNoop = () => () => {};
const getMounted = () => true;
const getServerMounted = () => false;

/**
 * Resolves the tone for a component. An explicit `tone` always wins.
 * Otherwise it checks system theme preferences, agreeing on dark by default.
 */
export function useBjorkTone(tone?: BjorkTone): BjorkTone {
  const mounted = useSyncExternalStore(subscribeNoop, getMounted, getServerMounted);
  const [systemTone, setSystemTone] = useState<BjorkTone>(() => {
    if (typeof window !== "undefined" && window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
      return "light";
    }
    return "dark";
  });

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const m = window.matchMedia("(prefers-color-scheme: light)");
    const handler = (e: MediaQueryListEvent) => setSystemTone(e.matches ? "light" : "dark");
    m.addEventListener("change", handler);
    return () => m.removeEventListener("change", handler);
  }, []);

  if (tone) return tone;
  if (!mounted) return "dark";
  return systemTone;
}
