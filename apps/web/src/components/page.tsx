import type { ReactNode } from "react";

export function Page({ children }: { children: ReactNode }) {
  return <div className="page-stack">{children}</div>;
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-header">
      <div>
        {eyebrow && <div className="eyebrow page-eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="page-header-actions">{actions}</div>}
    </div>
  );
}

export function SectionCard({
  title,
  description,
  action,
  children,
  className = "",
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-header">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {action && <div className="panel-action">{action}</div>}
      </div>
      {children}
    </section>
  );
}

export function StateMessage({
  kind,
  title,
  children,
  action,
}: {
  kind: "loading" | "empty" | "error" | "info" | "success";
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  const role = kind === "error" ? "alert" : "status";
  return (
    <div className={`state-message state-${kind}`} role={role}>
      <span className="state-indicator" aria-hidden="true">
        {kind === "loading"
          ? "…"
          : kind === "error"
            ? "!"
            : kind === "success"
              ? "✓"
              : "i"}
      </span>
      <div className="state-copy">
        <strong>{title}</strong>
        {children && <div>{children}</div>}
        {action && <div className="state-action">{action}</div>}
      </div>
    </div>
  );
}
