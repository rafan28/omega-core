import React, { useState } from "react";
import { IconMoon, IconSun } from "@tabler/icons-react";
import { currentTheme, setTheme, type Theme } from "../theme";

export function ThemeToggle({ className = "" }: { className?: string }) {
  const [theme, setThemeState] = useState<Theme>(() => currentTheme());
  const next: Theme = theme === "dark" ? "light" : "dark";
  const label = `Switch to ${next} theme`;

  return (
    <button
      type="button"
      className={`theme-toggle ${className}`.trim()}
      onClick={() => {
        setTheme(next);
        setThemeState(next);
      }}
      title={label}
      aria-label={label}
    >
      {theme === "dark" ? <IconSun size={14} stroke={1.7} /> : <IconMoon size={14} stroke={1.7} />}
    </button>
  );
}
