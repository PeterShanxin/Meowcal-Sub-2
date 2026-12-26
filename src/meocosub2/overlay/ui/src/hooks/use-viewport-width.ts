import { useEffect, useState } from "react";
import { currentScale } from "../lib/font-scale";

/** The width of the window in the page's own pixels. */
export function useViewportWidth(): number {
  const [width, setWidth] = useState(() =>
    typeof window === "undefined" ? 1024 : window.innerWidth / currentScale(),
  );

  useEffect(() => {
    const measure = (): void => setWidth(window.innerWidth / currentScale());
    window.addEventListener("resize", measure);
    window.addEventListener("font-scale-change", measure);
    return () => {
      window.removeEventListener("resize", measure);
      window.removeEventListener("font-scale-change", measure);
    };
  }, []);

  return width;
}
