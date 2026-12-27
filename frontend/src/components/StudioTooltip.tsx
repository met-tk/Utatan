import React, { useEffect, useRef, useState } from "react";

interface TooltipState {
  text: string;
  kbd?: string;
  x: number;
  y: number;
  above: boolean;
}

/**
 * Global zero-clutter dark studio tooltip observer.
 * Triggers gently after 220ms hover on any element bearing [data-tip].
 */
export const StudioTooltip: React.FC<{ enabled: boolean }> = ({ enabled }) => {
  const [tip, setTip] = useState<TooltipState | null>(null);
  const timerRef = useRef<number | null>(null);
  const activeElRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!enabled) {
      setTip(null);
      return;
    }

    const clear = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      activeElRef.current = null;
      setTip(null);
    };

    const onMouseOver = (e: MouseEvent) => {
      const target = (e.target as HTMLElement | null)?.closest<HTMLElement>("[data-tip]");
      if (!target) {
        if (activeElRef.current) clear();
        return;
      }
      if (target === activeElRef.current) return;
      clear();
      activeElRef.current = target;
      const text = target.getAttribute("data-tip") ?? "";
      const kbd = target.getAttribute("data-kbd") ?? undefined;
      if (!text) return;

      timerRef.current = window.setTimeout(() => {
        const rect = target.getBoundingClientRect();
        const cx = Math.max(88, Math.min(window.innerWidth - 88, rect.left + rect.width / 2));
        const showAbove = rect.bottom + 46 > window.innerHeight;
        setTip({
          text,
          kbd,
          x: cx,
          y: showAbove ? rect.top - 8 : rect.bottom + 8,
          above: showAbove,
        });
      }, 220);
    };

    const onMouseDown = () => clear();

    document.addEventListener("mouseover", onMouseOver);
    document.addEventListener("mousedown", onMouseDown);
    window.addEventListener("blur", clear);
    return () => {
      clear();
      document.removeEventListener("mouseover", onMouseOver);
      document.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("blur", clear);
    };
  }, [enabled]);

  if (!tip) return null;

  return (
    <div
      className={`studio-tooltip ${tip.above ? "above" : ""}`}
      style={{ left: tip.x, top: tip.y }}
    >
      <span>{tip.text}</span>
      {tip.kbd && <kbd className="studio-tooltip-kbd">{tip.kbd}</kbd>}
    </div>
  );
};
