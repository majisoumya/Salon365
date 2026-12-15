"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

export type PortalThemeMode = "dark" | "light";

interface PortalThemeContextValue {
  theme: PortalThemeMode;
  setTheme: (mode: PortalThemeMode) => void;
  toggleTheme: () => void;
}

const STORAGE_KEY = "salon360_admin_theme";

const PortalThemeContext = createContext<PortalThemeContextValue>({
  theme: "dark",
  setTheme: () => {},
  toggleTheme: () => {},
});

function applyHtmlTheme(mode: PortalThemeMode) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (mode === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}

export function PortalThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<PortalThemeMode>("dark");

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY) as PortalThemeMode | null;
      const initial: PortalThemeMode = saved === "light" ? "light" : "dark";
      setThemeState(initial);
      applyHtmlTheme(initial);
    } catch {
      applyHtmlTheme("dark");
    }
  }, []);

  const setTheme = useCallback((mode: PortalThemeMode) => {
    setThemeState(mode);
    applyHtmlTheme(mode);
    try {
      localStorage.setItem(STORAGE_KEY, mode);
    } catch {
      // Ignore storage errors
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => {
      const next: PortalThemeMode = prev === "dark" ? "light" : "dark";
      applyHtmlTheme(next);
      try {
        localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  }, []);

  return (
    <PortalThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
    </PortalThemeContext.Provider>
  );
}

export function usePortalTheme() {
  return useContext(PortalThemeContext);
}
