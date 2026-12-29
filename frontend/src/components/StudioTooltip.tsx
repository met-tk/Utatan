import React, { useEffect, useLayoutEffect, useRef, useState } from "react";

type TooltipPlacement = "below" | "above" | "right";

interface TooltipState {
  text: string;
  kbd?: string;
  anchorLeft: number;
  anchorRight: number;
  anchorTop: number;
  anchorBottom: number;
  placement: TooltipPlacement;
}

interface ResolvedPos {
  left: number;
  top: number;
  ready: boolean;
}

const VIEWPORT_PAD = 8;

/**
 * Global zero-clutter dark studio tooltip observer.
 * Triggers gently after 220ms hover on any element bearing [data-tip].
 * Left-rail controls pop tooltips to their right, and every tooltip is measured
 * after layout and strictly clamped inside the window viewport (never clipped).
 */
export const StudioTooltip: React.FC<{ enabled: boolean }> = ({ enabled }) => {
  const [tip, setTip] = useState<TooltipState | null>(null);
  const [pos, setPos] = useState<ResolvedPos>({ left: 0, top: 0, ready: false });
  const tipRef = useRef<HTMLDivElement | null>(null);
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
        const isLeftRail = rect.left < 72 || Boolean(target.closest(".tool-rail"));
        const placement: TooltipPlacement = isLeftRail
          ? "right"
          : rect.bottom + 46 > window.innerHeight
            ? "above"
            : "below";
        setPos({ left: 0, top: 0, ready: false });
        setTip({
          text,
          kbd,
          anchorLeft: rect.left,
          anchorRight: rect.right,
          anchorTop: rect.top,
          anchorBottom: rect.bottom,
          placement,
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

  useLayoutEffect(() => {
    if (!tip || !tipRef.current) return;
    const el = tipRef.current;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let left: number;
    let top: number;
    if (tip.placement === "right") {
      left = tip.anchorRight + 10;
      top = (tip.anchorTop + tip.anchorBottom) * 0.5 - h * 0.5;
      if (left + w + VIEWPORT_PAD > vw) {
        left = Math.max(VIEWPORT_PAD, tip.anchorLeft - w - 10);
      }
    } else {
      const cx = (tip.anchorLeft + tip.anchorRight) * 0.5;
      left = cx - w * 0.5;
      top = tip.placement === "above" ? tip.anchorTop - h - 8 : tip.anchorBottom + 8;
    }

    left = Math.max(VIEWPORT_PAD, Math.min(vw - w - VIEWPORT_PAD, left));
    top = Math.max(VIEWPORT_PAD, Math.min(vh - h - VIEWPORT_PAD, top));
    setPos({ left: Math.round(left), top: Math.round(top), ready: true });
  }, [tip]);

  if (!tip) return null;

  return (
    <div
      ref={tipRef}
      className={`studio-tooltip placement-${tip.placement}`}
      style={{
        left: pos.left,
        top: pos.top,
        visibility: pos.ready ? "visible" : "hidden",
      }}
    >
      <span>{tip.text}</span>
      {tip.kbd && <kbd className="studio-tooltip-kbd">{tip.kbd}</kbd>}
    </div>
  );
};
