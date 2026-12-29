import { useCallback, useEffect, useState } from "react";
import { get } from "../services/api";

export function useApi<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(
    () => get<T>(path).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message)),
    [path],
  );
  useEffect(() => { reload(); }, [reload]);
  return { data, error, reload };
}
