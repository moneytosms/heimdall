"use client";

import { Check, LockKeyhole } from "lucide-react";
import { Page, PageHeader, SectionCard, StateMessage } from "@/components/page";
import { ApiReadinessCard } from "@/components/resources";

export default function SettingsPage() {
  return (
    <Page>
      <PageHeader
        eyebrow="INSTANCE"
        title="Settings"
        description="Connection health and presentation preferences for this Heimdall instance."
      />
      <ApiReadinessCard />
      <SectionCard
        title="Operator access"
        description="Management access is verified on the server; the browser never receives the backend bearer token."
      >
        <div className="access-details">
          <div className="access-icon">
            <LockKeyhole size={17} aria-hidden="true" />
          </div>
          <div>
            <strong>Server-side API proxy</strong>
            <span>
              Protected requests use an HttpOnly session and same-origin CSRF
              check.
            </span>
          </div>
          <span className="status-pill status-approved">
            <Check size={12} aria-hidden="true" /> Enabled
          </span>
        </div>
        <StateMessage kind="info" title="Secrets are not shown here">
          Configure operator and provider credentials through the local server
          environment. No key is sent to a browser-visible setting.
        </StateMessage>
      </SectionCard>
    </Page>
  );
}
