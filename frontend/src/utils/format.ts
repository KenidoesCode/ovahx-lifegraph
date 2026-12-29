export const pct = (ratio: number | null | undefined) => (ratio == null ? "N/A" : `${(ratio * 100).toFixed(1)}%`);
export const score = (value: number | null | undefined) => (value == null ? "N/A" : value.toFixed(1));
export const num = (value: number) => value.toLocaleString("en-US");

export const SUPPORTED = [".csv", ".json", ".txt"];
export const unsupportedFiles = (names: string[]) =>
  names.filter((n) => !SUPPORTED.some((ext) => n.toLowerCase().endsWith(ext)));
