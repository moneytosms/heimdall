import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Heimdall · Experiment. Govern. Release.",
    template: "%s · Heimdall",
  },
  description:
    "Self-hosted control plane for AI agent behavioural releases, experiments and governance.",
};

function ShellFallback() {
  return (
    <div className="boot-state" role="status">
      Loading Heimdall…
    </div>
  );
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <Suspense fallback={<ShellFallback />}>
          <AppShell>{children}</AppShell>
        </Suspense>
      </body>
    </html>
  );
}
