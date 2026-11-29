"use client";

import {
  Activity,
  FlaskConical,
  Gauge,
  Moon,
  Search,
  Settings2,
  ShieldCheck,
  Sun,
  UsersRound,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { PreviewContext } from "@/components/preview-context";
import { LoginScreen } from "@/components/login-screen";
import { requestJson } from "@/lib/api";

const navigation = [
  { label: "Overview", href: "/", icon: Gauge },
  { label: "Agents", href: "/agents", icon: UsersRound },
  { label: "Experiments", href: "/experiments", icon: FlaskConical },
  { label: "Runs", href: "/runs", icon: Activity },
  { label: "Governance", href: "/governance", icon: ShieldCheck },
  { label: "Inspector", href: "/inspector", icon: Search },
  { label: "Settings", href: "/settings", icon: Settings2 },
];

function titleForPath(pathname: string): string {
  const item = navigation.find(
    (entry) =>
      entry.href === pathname ||
      (entry.href !== "/" && pathname.startsWith(`${entry.href}/`)),
  );
  if (pathname.startsWith("/operations/")) return "Operation review";
  return item?.label ?? "Workspace";
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const preview = searchParams.get("preview") === "fixtures";
  const [sessionState, setSessionState] = useState<
    "checking" | "ready" | "authenticated" | "not_configured" | "unavailable"
  >("checking");
  const [retryCount, setRetryCount] = useState(0);
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    if (preview) return;
    let cancelled = false;
    fetch("/api/session", { cache: "no-store", credentials: "same-origin" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Sign-in configuration unavailable.");
        return (await response.json()) as {
          authenticated?: boolean;
          configured?: boolean;
        };
      })
      .then((result) => {
        if (cancelled) return;
        setSessionState(
          result.authenticated
            ? "authenticated"
            : result.configured
              ? "ready"
              : "not_configured",
        );
      })
      .catch(() => {
        if (!cancelled) setSessionState("unavailable");
      });
    return () => {
      cancelled = true;
    };
  }, [preview, retryCount]);

  function togglePreview() {
    const params = new URLSearchParams(searchParams.toString());
    if (preview) params.delete("preview");
    else params.set("preview", "fixtures");
    const query = params.toString();
    router.push(`${pathname}${query ? `?${query}` : ""}`);
  }

  function toggleTheme() {
    const nextTheme = theme === "dark" ? "light" : "dark";
    setTheme(nextTheme);
    document.documentElement.dataset.theme = nextTheme;
  }

  function hrefFor(href: string) {
    return preview ? `${href}?preview=fixtures` : href;
  }

  async function signOut() {
    try {
      await requestJson<unknown>("/api/session", { method: "DELETE" });
      setSessionState("ready");
    } catch {
      setSessionState("unavailable");
    }
  }

  if (!preview && sessionState !== "authenticated") {
    return (
      <PreviewContext.Provider value={false}>
        <LoginScreen
          state={sessionState === "checking" ? "checking" : sessionState}
          onRetry={() => setRetryCount((count) => count + 1)}
          onAuthenticated={() => setSessionState("authenticated")}
        />
      </PreviewContext.Provider>
    );
  }

  return (
    <PreviewContext.Provider value={preview}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <div className="app-frame">
        <aside className="sidebar" aria-label="Application sidebar">
          <Link className="brand" href={hrefFor("/")}>
            <span className="brand-mark" aria-hidden="true">
              H
            </span>
            <span className="brand-copy">
              <strong>Heimdall</strong>
              <small>Experiment. Govern. Release.</small>
            </span>
          </Link>

          <div className="workspace-select">
            <span className="eyebrow">WORKSPACE</span>
            <div className="workspace-current">
              <span className="workspace-dot" aria-hidden="true" />
              <span>Local control plane</span>
              <span className="workspace-mark" aria-hidden="true">
                LOCAL
              </span>
            </div>
          </div>

          <nav className="primary-nav" aria-label="Primary navigation">
            <span className="eyebrow nav-caption">CONTROL ROOM</span>
            {navigation.map(({ label, href, icon: Icon }) => {
              const active =
                href === pathname ||
                (href !== "/" && pathname.startsWith(`${href}/`));
              return (
                <Link
                  key={href}
                  className={`nav-link${active ? " is-active" : ""}`}
                  href={hrefFor(href)}
                  aria-current={active ? "page" : undefined}
                >
                  <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
                  <span>{label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="sidebar-bottom">
            <div className="privacy-note">
              <ShieldCheck size={16} aria-hidden="true" />
              <div>
                <strong>Operator controls</strong>
                <span>Approvals stay explicit</span>
              </div>
            </div>
            <button
              className="theme-toggle"
              onClick={toggleTheme}
              type="button"
            >
              {theme === "dark" ? (
                <Sun size={16} aria-hidden="true" />
              ) : (
                <Moon size={16} aria-hidden="true" />
              )}
              <span>
                {theme === "dark" ? "Light appearance" : "Dark appearance"}
              </span>
            </button>
            <div className="sidebar-footnote">
              <span>HEIMDALL</span>
              <span>LOCAL FIRST</span>
            </div>
          </div>
        </aside>

        <div className="main-column">
          <header className="topbar">
            <div className="breadcrumbs" aria-label="Breadcrumb">
              <span>Workspace</span>
              <span className="breadcrumb-divider" aria-hidden="true">
                /
              </span>
              <strong>{titleForPath(pathname)}</strong>
            </div>
            <div className="topbar-actions">
              <span className="self-hosted-chip">
                <span className="status-dot" aria-hidden="true" />
                Self-hosted
              </span>
              <button
                className={`button button-small ${preview ? "button-preview-active" : "button-secondary"}`}
                type="button"
                aria-pressed={preview}
                onClick={togglePreview}
              >
                {preview ? "Exit fixture preview" : "Preview fixtures"}
              </button>
              {!preview && (
                <button
                  className="button button-small button-quiet"
                  type="button"
                  onClick={signOut}
                >
                  Sign out
                </button>
              )}
            </div>
          </header>

          {preview && (
            <div className="preview-banner" role="status">
              <span className="preview-banner-mark">PREVIEW</span>
              <span>
                Contract fixtures only. Live reads and mutations are disabled.
              </span>
              <button type="button" onClick={togglePreview}>
                Exit preview
              </button>
            </div>
          )}

          <main id="main-content" className="main-content" tabIndex={-1}>
            {children}
          </main>
          <footer className="app-footer">
            <span>Heimdall · Experiment. Govern. Release.</span>
            <span>Local-first operator console</span>
          </footer>
        </div>
      </div>
    </PreviewContext.Provider>
  );
}
