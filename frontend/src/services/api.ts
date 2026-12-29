export class ApiError extends Error {
  constructor(message: string, public status: number, public body?: any) { super(message); }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError("Cannot reach the local LifeGraph server. Is `make demo` still running?", 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(body?.detail ?? `Request failed (${res.status})`, res.status, body);
  }
  return res;
}

export const get = <T>(path: string) => send(path).then((r) => r.json() as Promise<T>);

export const post = <T>(path: string, body: unknown) =>
  send(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then((r) => r.json() as Promise<T>);

export const upload = (files: File[]) => {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  return send("/ingest/upload", { method: "POST", body: form }).then((r) => r.json() as Promise<{ run_id: number }>);
};

export async function download(path: string, body: unknown, filename: string) {
  const res = await send(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
