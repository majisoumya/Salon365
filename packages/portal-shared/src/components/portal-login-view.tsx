"use client";

import React, { useEffect, useState } from "react";
import { Lock, Mail, Moon, ShieldCheck, Sun } from "lucide-react";
import { confirmStaffPasswordReset, requestStaffPasswordReset } from "../api/client";
import { validateLoginInput, validatePasswordResetInput } from "../validation/validators";
import { usePortalAuth } from "./portal-auth-provider";
import { usePortalTheme } from "./portal-theme-provider";
import { PortalBadge, PortalButton, PortalCard, PortalInput } from "./ui";

export function PortalLoginView({
  portalTitle,
  portalSubtitle,
  roleLabel,
}: {
  portalTitle: string;
  portalSubtitle: string;
  roleLabel: string;
}) {
  const { login } = usePortalAuth();
  const { theme, toggleTheme } = usePortalTheme();
  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [challengeToken, setChallengeToken] = useState("");
  const [otp, setOtp] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("expired") === "1") {
        setSessionExpired(true);
      }
    }
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);
    const validationErr = validateLoginInput(email, password);
    if (validationErr) {
      setErrorMsg(validationErr);
      return;
    }
    setSubmitting(true);
    try {
      await login(email, password);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRequestReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const res = await requestStaffPasswordReset(email.trim());
      setChallengeToken(res.challenge_token);
      setInfoMsg(
        res.dev_otp
          ? `Verification code (dev): ${res.dev_otp}`
          : "If your email is registered, a 6-digit verification code has been sent."
      );
      setMode("reset");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to request reset code.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    const validationErr = validatePasswordResetInput(otp, newPassword);
    if (validationErr) {
      setErrorMsg(validationErr);
      return;
    }
    setSubmitting(true);
    try {
      await confirmStaffPasswordReset({
        challenge_token: challengeToken,
        otp: otp.trim(),
        new_password: newPassword,
      });
      setInfoMsg("Password updated. Sign in with your new password.");
      setPassword("");
      setMode("login");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to reset password.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8 relative">
      <button
        type="button"
        onClick={toggleTheme}
        title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
        aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
        className="absolute top-4 right-4 p-2 rounded-xl border border-border bg-card hover:bg-muted text-foreground transition-colors cursor-pointer"
      >
        {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
      </button>
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center space-y-2 mb-6">
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-primary/10 text-primary text-[11px] font-semibold">
          <ShieldCheck className="w-3.5 h-3.5" />
          {roleLabel} · Authorized Staff Access
        </div>
        <h1 className="text-2xl font-extrabold tracking-tight text-foreground">{portalTitle}</h1>
        <p className="text-xs text-muted-foreground">{portalSubtitle}</p>
      </div>
      <PortalCard className="w-full max-w-md mx-auto p-6 sm:p-8 space-y-6 shadow-elevation">

        {sessionExpired && !errorMsg && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-800">
            Your session has expired. Please sign in again.
          </div>
        )}
        {errorMsg && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">
            {errorMsg}
          </div>
        )}
        {infoMsg && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-700">
            {infoMsg}
          </div>
        )}

        {mode === "login" && (
          <form onSubmit={handleLogin} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Work Email</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-muted-foreground absolute left-3 top-3" />
                <PortalInput
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="staff@salon360.com"
                  className="pl-9"
                  required
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-muted-foreground absolute left-3 top-3" />
                <PortalInput
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="pl-9"
                  required
                />
              </div>
            </div>
            <PortalButton type="submit" disabled={submitting} className="w-full py-2.5">
              {submitting ? "Signing in..." : "Sign In"}
            </PortalButton>
            <button
              type="button"
              onClick={() => {
                setErrorMsg(null);
                setMode("forgot");
              }}
              className="w-full text-center text-xs font-medium text-muted-foreground hover:text-primary cursor-pointer"
            >
              Forgot password?
            </button>
          </form>
        )}

        {mode === "forgot" && (
          <form onSubmit={handleRequestReset} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Registered Email</label>
              <PortalInput
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="staff@salon360.com"
                required
              />
            </div>
            <PortalButton type="submit" disabled={submitting} className="w-full py-2.5">
              {submitting ? "Sending..." : "Send Reset Code"}
            </PortalButton>
            <button
              type="button"
              onClick={() => setMode("login")}
              className="w-full text-center text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer"
            >
              Back to Sign In
            </button>
          </form>
        )}

        {mode === "reset" && (
          <form onSubmit={handleConfirmReset} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">6-Digit Code</label>
              <PortalInput
                type="text"
                value={otp}
                onChange={(e) => setOtp(e.target.value)}
                placeholder="123456"
                required
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">New Password</label>
              <PortalInput
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Min 8 characters"
                required
              />
            </div>
            <PortalButton type="submit" disabled={submitting} className="w-full py-2.5">
              {submitting ? "Updating..." : "Reset Password"}
            </PortalButton>
          </form>
        )}
      </PortalCard>
    </div>
  );
}
