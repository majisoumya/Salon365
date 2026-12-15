"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

export type AdminThemeMode = "dark" | "light";

interface AdminThemeContextValue {
  theme: AdminThemeMode;
  setTheme: (mode: AdminThemeMode) => void;
  toggleTheme: () => void;
}

const STORAGE_KEY = "salon360_admin_theme";

const AdminThemeContext = createContext<AdminThemeContextValue>({
  theme: "dark",
  setTheme: () => {},
  toggleTheme: () => {},
});

function applyHtmlTheme(mode: AdminThemeMode) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (mode === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}

export function AdminThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<AdminThemeMode>("dark");

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY) as AdminThemeMode | null;
      const initial: AdminThemeMode = saved === "light" ? "light" : "dark";
      setThemeState(initial);
      applyHtmlTheme(initial);
    } catch {
      applyHtmlTheme("dark");
    }
  }, []);

  const setTheme = useCallback((mode: AdminThemeMode) => {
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
      const next: AdminThemeMode = prev === "dark" ? "light" : "dark";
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
    <AdminThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
    </AdminThemeContext.Provider>
  );
}

export function useAdminTheme() {
  return useContext(AdminThemeContext);
}
