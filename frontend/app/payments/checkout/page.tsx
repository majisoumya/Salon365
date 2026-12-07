"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  CreditCard,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

interface PublicPaymentStatus {
  payment_id: string;
  appointment_id?: string | null;
  status: string;
  amount: string;
  currency: string;
  gateway: string;
  gateway_link_id?: string | null;
  payment_url?: string | null;
  expires_at?: string | null;
  paid_at?: string | null;
  failure_reason?: string | null;
  sync_status?: string | null;
}

function CheckoutStatusContent() {
  const searchParams = useSearchParams();
  const paymentId = searchParams.get("payment_id");
  const linkId = searchParams.get("link_id");

  const [payment, setPayment] = useState<PublicPaymentStatus | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [isRetrying, setIsRetrying] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadStatus = useCallback(async () => {
    if (!paymentId) {
      setErrorMsg("Missing payment reference in checkout URL.");
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/public/${paymentId}/status`);
      if (res.ok) {
        setPayment(await res.json());
      } else {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err?.message || "Unable to retrieve payment status.");
      }
    } catch {
      setErrorMsg("Network error connecting to Salon360 payment server.");
    } finally {
      setIsLoading(false);
    }
  }, [paymentId]);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  const handleSyncWithGateway = async () => {
    if (!paymentId) return;
    setIsSyncing(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/public/${paymentId}/sync`, {
        method: "POST",
      });
      if (res.ok) {
        setPayment(await res.json());
      } else {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err?.message || "Gateway status check failed.");
      }
    } catch {
      setErrorMsg("Unable to contact payment verification service.");
    } finally {
      setIsSyncing(false);
    }
  };

  const handleRetryPaymentLink = async () => {
    if (!payment?.appointment_id) return;
    setIsRetrying(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/payments/advance-link`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          appointment_id: payment.appointment_id,
          retry_failed: true,
        }),
      });
      if (res.ok) {
        const newPay = await res.json();
        if (newPay.payment_url) {
          window.location.href = newPay.payment_url;
          return;
        }
        setPayment({
          payment_id: newPay.id,
          appointment_id: newPay.appointment_id,
          status: newPay.status,
          amount: newPay.amount,
          currency: newPay.currency,
          gateway: newPay.gateway,
          gateway_link_id: newPay.gateway_link_id,
          payment_url: newPay.payment_url,
          expires_at: newPay.expires_at,
        });
      } else {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err?.message || "Unable to generate a retry payment link.");
      }
    } catch {
      setErrorMsg("Network error creating retry payment link.");
    } finally {
      setIsRetrying(false);
    }
  };

  return (
    <div className="min-h-screen bg-background py-10 px-4 flex flex-col items-center justify-center">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center space-y-1">
          <div className="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center mx-auto mb-2">
            <ShieldCheck className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-black tracking-tight text-foreground">
            Salon360 Hosted Payment Status
          </h1>
          <p className="text-xs text-muted-foreground">
            Zero card data is processed or stored on Salon360 servers (SAQ-A).
          </p>
        </div>

        <Card className="border-border shadow-elevation">
          <CardHeader className="border-b border-border bg-muted/40 py-3.5 px-5 flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
              Deposit Reference
            </CardTitle>
            {payment && (
              <Badge
                variant={
                  payment.status === "paid"
                    ? "success"
                    : payment.status === "pending"
                    ? "warning"
                    : payment.status === "failed" || payment.status === "expired"
                    ? "destructive"
                    : "muted"
                }
              >
                {payment.status.toUpperCase()}
              </Badge>
            )}
          </CardHeader>

          <CardContent className="p-5 space-y-4 text-xs">
            {isLoading ? (
              <div className="py-8 text-center text-muted-foreground space-y-2">
                <RefreshCw className="w-5 h-5 animate-spin mx-auto text-primary" />
                <p>Checking authoritative payment record...</p>
              </div>
            ) : errorMsg ? (
              <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 space-y-2">
                <div className="font-bold flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4" /> Lookup Error
                </div>
                <p>{errorMsg}</p>
              </div>
            ) : payment ? (
              <>
                <div className="flex items-center justify-between py-2 border-b border-border">
                  <span className="text-muted-foreground">Amount Due:</span>
                  <span className="text-lg font-black font-mono text-foreground">
                    ₹{payment.amount} {payment.currency}
                  </span>
                </div>

                <div className="space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Gateway Adapter:</span>
                    <span className="font-semibold font-mono">{payment.gateway}</span>
                  </div>
                  {(payment.gateway_link_id || linkId) && (
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">Link ID:</span>
                      <span className="font-mono text-[11px]">
                        {payment.gateway_link_id || linkId}
                      </span>
                    </div>
                  )}
                  {payment.expires_at && payment.status === "pending" && (
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground flex items-center gap-1">
                        <Clock className="w-3.5 h-3.5" /> Link Expires:
                      </span>
                      <span>{new Date(payment.expires_at).toLocaleString()}</span>
                    </div>
                  )}
                  {payment.paid_at && (
                    <div className="flex items-center justify-between text-emerald-600 dark:text-emerald-400 font-semibold">
                      <span className="flex items-center gap-1">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Verified Paid At:
                      </span>
                      <span>{new Date(payment.paid_at).toLocaleString()}</span>
                    </div>
                  )}
                  {payment.failure_reason && (
                    <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-600 dark:text-rose-400 flex items-start gap-2">
                      <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>{payment.failure_reason}</span>
                    </div>
                  )}
                </div>

                {payment.gateway === "test_mode" && payment.status === "pending" && (
                  <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-800 dark:text-amber-300 leading-relaxed">
                    <strong>Sandbox / Test Integration Boundary:</strong> Payment confirmation is
                    enforced strictly via signed backend webhooks (`POST /api/v1/payments/webhook/test_mode`)
                    or authoritative gateway polling. Live gateway credentials are not yet configured.
                  </div>
                )}

                <div className="flex flex-col gap-2 pt-2">
                  {(payment.status === "failed" || payment.status === "expired") &&
                    payment.appointment_id && (
                      <Button
                        size="sm"
                        onClick={handleRetryPaymentLink}
                        isLoading={isRetrying}
                        className="w-full gap-1.5 text-xs font-bold bg-amber-600 hover:bg-amber-700 text-white"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        Retry Deposit Payment Link
                      </Button>
                    )}
                  <Button
                    size="sm"
                    onClick={handleSyncWithGateway}
                    isLoading={isSyncing}
                    className="w-full gap-1.5 text-xs font-bold"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    Refresh Status from Gateway
                  </Button>
                  <Link
                    href="/account"
                    className="w-full inline-flex items-center justify-center py-2 text-xs font-semibold text-primary hover:underline gap-1"
                  >
                    <ShieldCheck className="w-3.5 h-3.5" /> View My Booked Appointments
                  </Link>
                  <Link
                    href="/book"
                    className="w-full inline-flex items-center justify-center py-2 text-xs font-semibold text-muted-foreground hover:text-foreground gap-1"
                  >
                    <ArrowLeft className="w-3.5 h-3.5" /> Return to Booking Portal
                  </Link>
                </div>
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function HostedPaymentCheckoutPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-background text-xs text-muted-foreground">
          <CreditCard className="w-5 h-5 mr-2 animate-pulse text-primary" /> Loading payment
          checkout status...
        </div>
      }
    >
      <CheckoutStatusContent />
    </Suspense>
  );
}
