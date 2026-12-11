import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export function usePoll<T>(path: string, intervalMs = 5000) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const tickRef = useRef<() => void>(() => undefined);

  useEffect(() => {
    let stopped = false;
    let inFlight = false;
    setData(null);
    setError("");
    setLoading(true);

    const tick = () => {
      if (stopped || inFlight) return;
      inFlight = true;
      api<T>(path)
        .then((body) => {
          if (stopped) return;
          setData(body);
          setError("");
        })
        .catch((reason: unknown) => {
          if (!stopped) setError(reason instanceof Error ? reason.message : "Request failed");
        })
        .finally(() => {
          inFlight = false;
          if (!stopped) setLoading(false);
        });
    };

    tickRef.current = tick;
    tick();
    const id = window.setInterval(tick, intervalMs);
    return () => {
      stopped = true;
      tickRef.current = () => undefined;
      window.clearInterval(id);
    };
  }, [path, intervalMs]);

  const refresh = useCallback(() => tickRef.current(), []);
  return { data, error, loading, refresh };
}
