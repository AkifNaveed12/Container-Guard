"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Box,
  CheckCircle2,
  FileSearch,
  LogOut,
  Moon,
  Settings,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Siren,
  Sun,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useTheme } from "@/components/providers";
import { SeverityBadge } from "@/components/severity-badge";
import { ApiError, apiRequest, type AuthMeResponse } from "@/lib/api";

const PLANNED_SCREENS = [
  { name: "Overview", phase: "H3", icon: Activity },
  { name: "Containers", phase: "H3", icon: Box },
  { name: "Findings", phase: "H3", icon: ShieldAlert },
  { name: "Image Scans", phase: "H4", icon: FileSearch },
  { name: "Runtime Alerts", phase: "H9", icon: Siren },
  { name: "Incidents", phase: "H5–H7", icon: Shield },
  { name: "Response & Audit", phase: "H8", icon: ShieldCheck },
  { name: "Settings", phase: "H7", icon: Settings },
] as const;

export default function HomePage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { theme, toggleTheme } = useTheme();
  const [logoutError, setLogoutError] = useState<string | null>(null);

  const meQuery = useQuery<AuthMeResponse, ApiError>({
    queryKey: ["auth", "me"],
    queryFn: () => apiRequest<AuthMeResponse>("/api/v1/auth/me"),
  });

  useEffect(() => {
    if (meQuery.error?.status === 401) {
      router.replace("/login");
    }
  }, [meQuery.error, router]);

  async function handleLogout() {
    setLogoutError(null);
    try {
      await apiRequest<void>("/api/v1/auth/logout", { method: "POST" });
      queryClient.clear();
      router.replace("/login");
    } catch (err) {
      setLogoutError(err instanceof ApiError ? err.message : "Failed to sign out");
    }
  }

  if (meQuery.isPending) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-canvas p-6">
        <div className="w-full max-w-lg animate-pulse rounded-xl border border-border bg-surface p-6">
          <div className="mb-3 h-5 w-40 rounded bg-elevated" />
          <div className="h-4 w-72 rounded bg-elevated" />
        </div>
      </main>
    );
  }

  if (meQuery.isError && meQuery.error.status !== 401) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-canvas p-6">
        <div
          role="alert"
          className="w-full max-w-lg rounded-xl border border-critical/40 bg-surface p-6"
        >
          <div className="mb-2 flex items-center gap-2 text-critical">
            <ShieldAlert className="h-5 w-5" aria-hidden="true" />
            <h1 className="text-base font-semibold">API connectivity error</h1>
          </div>
          <p className="text-sm text-muted">{meQuery.error.message}</p>
        </div>
      </main>
    );
  }

  if (!meQuery.data) {
    return null;
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <Shield className="h-6 w-6 text-accent" aria-hidden="true" />
            <div>
              <span className="text-base font-semibold tracking-tight">ContainerGuard</span>
              <span className="ml-2 rounded border border-border bg-elevated px-2 py-0.5 font-mono text-xs text-muted">
                H0 Foundation
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="font-mono text-xs text-muted">
              signed in as <strong className="text-ink">{meQuery.data.username}</strong>
            </span>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              className="rounded-lg border border-border bg-elevated p-2 text-ink transition hover:border-accent"
            >
              {theme === "dark" ? (
                <Sun className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Moon className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-elevated px-3 py-1.5 text-sm font-medium text-ink transition hover:border-critical hover:text-critical"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        {logoutError ? (
          <div
            role="alert"
            className="rounded-lg border border-critical/40 bg-critical/10 p-3 text-sm text-critical"
          >
            {logoutError}
          </div>
        ) : null}

        <section className="rounded-xl border border-border bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-lg font-semibold">Platform Foundations Ready</h1>
              <p className="mt-1 text-sm text-muted">
                Authenticated session active, CSRF protection verified, and OpenAPI TypeScript
                contracts wired.
              </p>
            </div>
            <div className="inline-flex items-center gap-2 rounded-lg border border-healthy/40 bg-healthy/10 px-3 py-1.5 text-sm font-medium text-healthy">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              <span>API & Web Healthy</span>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2">
            <span className="mr-2 text-xs font-medium uppercase tracking-wider text-muted">
              Severity tokens:
            </span>
            <SeverityBadge severity="critical" />
            <SeverityBadge severity="high" />
            <SeverityBadge severity="medium" />
            <SeverityBadge severity="low" />
            <SeverityBadge severity="info" />
          </div>
        </section>

        <section aria-labelledby="screens-heading">
          <h2
            id="screens-heading"
            className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted"
          >
            Console Modules (FR-UI-01 .. FR-UI-08)
          </h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {PLANNED_SCREENS.map((screen) => {
              const Icon = screen.icon;
              return (
                <div key={screen.name} className="rounded-xl border border-border bg-surface p-4">
                  <div className="flex items-center justify-between">
                    <Icon className="h-5 w-5 text-accent" aria-hidden="true" />
                    <span className="rounded bg-elevated px-2 py-0.5 font-mono text-xs text-muted">
                      Phase {screen.phase}
                    </span>
                  </div>
                  <p className="mt-3 font-medium text-ink">{screen.name}</p>
                  <p className="mt-1 text-xs text-muted">Scheduled in upcoming phase</p>
                </div>
              );
            })}
          </div>
        </section>
      </main>
    </div>
  );
}
