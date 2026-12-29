import type { ReactNode } from "react";

export const Synthetic = () => <span className="synthetic">SYNTHETIC DATA</span>;

export function PageHead({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1><p>{children}</p></div>
      <Synthetic />
    </div>
  );
}

export function Panel({ title, aside, children, flush, label }: { title: string; aside?: ReactNode; children: ReactNode; flush?: boolean; label?: string }) {
  return (
    <section className="panel" aria-label={label ?? title}>
      <header><h2>{title}</h2>{aside}</header>
      {flush ? children : <div className="body">{children}</div>}
    </section>
  );
}

const SHAPES: Record<string, ReactNode> = {
  ok: <rect width="8" height="8" />,
  warn: <path d="M4 0 8 8H0Z" />,
  bad: <path d="M1 0 4 3 7 0 8 1 5 4 8 7 7 8 4 5 1 8 0 7 3 4 0 1Z" />,
  idle: <circle cx="4" cy="4" r="3" fill="none" stroke="currentColor" />,
};
const TONE: Record<string, string> = {
  SUCCESS: "ok", IMPORTED: "ok", MATCH: "ok", GENERATED: "ok", LINKED: "ok", SEPARATE: "ok",
  "VERIFIED AGAINST SOURCE": "ok",
  FAILED: "bad", REJECTED: "bad", BLOCKED: "bad",
  RUNNING: "warn", PENDING: "idle", ALREADY_IMPORTED: "idle", "AGE AMBIGUOUS": "warn", "REVIEW REQUIRED": "warn",
  "ILLUSTRATIVE — NOT VERIFIED": "warn", "NOT COUNTED": "idle", CLOSED: "idle",
};

/** Status is always spelled out and carries its own shape and border, never colour alone. */
export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? "idle";
  return (
    <span className={`status ${tone}`}>
      <svg viewBox="0 0 8 8" fill="currentColor" aria-hidden="true">{SHAPES[tone]}</svg>
      {value.replace(/_/g, " ")}
    </span>
  );
}

export const ErrorNote = ({ message }: { message: string | null }) =>
  message ? <div className="notice error" role="alert">{message}</div> : null;
