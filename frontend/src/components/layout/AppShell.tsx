"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  FlaskConical,
  GitCompare,
  Home,
  Menu,
  MessageCircleQuestion,
  ShieldAlert,
  X,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { getHealth } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { HealthResponse } from "@/types/api";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Home", icon: Home },
  { href: "/knowledge-base", label: "My Documents", icon: BookOpen },
  { href: "/assistant", label: "Ask Questions", icon: MessageCircleQuestion },
  { href: "/comparison", label: "Compare Medicines", icon: GitCompare },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let active = true;
    getHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (active) setHealthError(true);
      });
    return () => {
      active = false;
    };
  }, [pathname]);

  const navContent = (
    <nav className="flex flex-col gap-1.5 px-3 py-4">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={() => setMobileOpen(false)}
            className={cn(
              "flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors",
              isActive
                ? "bg-teal-50 text-teal-800 border border-teal-200/80"
                : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            )}
          >
            <Icon className={cn("h-4 w-4", isActive ? "text-teal-600" : "text-slate-400")} />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );

  const systemReady = !healthError && health?.status === "ok" && health?.llm_configured;

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      {/* Compact Educational Notice */}
      <div className="border-b border-amber-200/80 bg-amber-50 px-4 py-1.5 text-xs text-amber-900">
        <div className="mx-auto flex max-w-7xl items-center justify-center gap-2 text-center">
          <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-700" />
          <span>
            For study and reference only — not medical advice, diagnosis, or prescribing guidance.
          </span>
        </div>
      </div>

      <div className="flex flex-1">
        {/* Desktop Sidebar */}
        <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
          <div className="flex items-center gap-2.5 border-b border-slate-100 px-5 py-4">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-600 text-white shadow-xs">
              <FlaskConical className="h-5 w-5" />
            </div>
            <div>
              <div className="text-base font-bold tracking-tight text-slate-900">PharmaLens</div>
              <div className="text-xs text-slate-500">Medicine Guide Assistant</div>
            </div>
          </div>

          <div className="flex-1">{navContent}</div>

          {/* Simple Status Pill */}
          <div className="border-t border-slate-100 p-4">
            <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5">
              <span className="text-xs font-medium text-slate-600">Assistant</span>
              {healthError ? (
                <Badge tone="red">Offline</Badge>
              ) : !health ? (
                <Badge tone="neutral">Connecting...</Badge>
              ) : systemReady ? (
                <Badge tone="emerald">Ready</Badge>
              ) : (
                <Badge tone="amber">Needs API Key</Badge>
              )}
            </div>
          </div>
        </aside>

        {/* Main Content */}
        <div className="flex flex-1 flex-col min-w-0">
          {/* Mobile Header */}
          <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
            <Link href="/dashboard" className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-600 text-white">
                <FlaskConical className="h-4 w-4" />
              </div>
              <span className="font-bold text-slate-900">PharmaLens</span>
            </Link>
            <button
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </header>

          {mobileOpen && (
            <div className="border-b border-slate-200 bg-white lg:hidden">{navContent}</div>
          )}

          <main className="flex-1 p-4 sm:p-6 lg:p-8">
            <div className="mx-auto max-w-5xl">{children}</div>
          </main>
        </div>
      </div>
    </div>
  );
}
