import { useEffect, useState } from "react";
import { listenTauri } from "./use-tauri";

/** How much of the update package has arrived, or null when that is unknown. */
export function useUpdatePercent(installing: boolean): number | null {
  const [percent, setPercent] = useState<number | null>(null);
  useEffect(() => {
    if (!installing) return;
    let disposed = false;
    let unlisten: (() => void) | null = null;
    void listenTauri("update-progress", (event) => {
      setPercent((event as { payload: number | null }).payload);
    })
      .then((stop) => {
        if (disposed) stop?.();
        else unlisten = stop;
      })
      .catch(() => undefined);
    return () => {
      disposed = true;
      unlisten?.();
      setPercent(null);
    };
  }, [installing]);
  return percent;
}
