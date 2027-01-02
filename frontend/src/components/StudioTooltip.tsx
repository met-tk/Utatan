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
  instant: boolean;
}

interface ResolvedPos {
  left: number;
  top: number;
  ready: boolean;
}

const VIEWPORT_PAD = 8;
const INITIAL_DELAY_MS = 220;
const WARM_GRACE_MS = 320;

/**
 * Global zero-clutter dark studio tooltip observer.
 * Triggers gently after 220ms on first hover, then switches instantaneously (0ms)
 * while already visible or within the 320ms warm grace window after leaving a target.
 * Left-rail and expression-sidebar controls pop tooltips to their right, and every
 * tooltip is measured after layout and strictly clamped inside the window viewport.
 */
export const StudioTooltip: React.FC<{ enabled: boolean }> = ({ enabled }) => {
  const [tip, setTip] = useState<TooltipState | null>(null);
  const [pos, setPos] = useState<ResolvedPos>({ left: 0, top: 0, ready: false });
  const tipRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const activeElRef = useRef<HTMLElement | null>(null);
  const isVisibleRef = useRef<boolean>(false);
  const warmUntilRef = useRef<number>(0);

  useEffect(() => {
    if (!enabled) {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      activeElRef.current = null;
      isVisibleRef.current = false;
      warmUntilRef.current = 0;
      setTip(null);
      return;
    }

    const cancelTimer = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const hide = (preserveWarm: boolean) => {
      cancelTimer();
      if (preserveWarm && isVisibleRef.current) {
        warmUntilRef.current = performance.now() + WARM_GRACE_MS;
      } else if (!preserveWarm) {
        warmUntilRef.current = 0;
      }
      isVisibleRef.current = false;
      activeElRef.current = null;
      setTip(null);
    };

    const showForTarget = (target: HTMLElement, instant: boolean) => {
      if (!target.isConnected) return;
      const text = target.getAttribute("data-tip") ?? "";
      if (!text) return;
      const rect = target.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) return;

      const kbd = target.getAttribute("data-kbd") ?? undefined;
      const isLeftRail =
        rect.left < 72 ||
        Boolean(target.closest(".tool-rail")) ||
        Boolean(target.closest(".expr-sidebar"));
      const placement: TooltipPlacement = isLeftRail
        ? "right"
        : rect.bottom + 46 > window.innerHeight
          ? "above"
          : "below";

      if (!isVisibleRef.current) {
        setPos({ left: 0, top: 0, ready: false });
      }
      isVisibleRef.current = true;
      warmUntilRef.current = performance.now() + WARM_GRACE_MS;
      setTip({
        text,
        kbd,
        anchorLeft: rect.left,
        anchorRight: rect.right,
        anchorTop: rect.top,
        anchorBottom: rect.bottom,
        placement,
        instant,
      });
    };

    const onMouseOver = (e: MouseEvent) => {
      const target =
        e.target instanceof Element ? e.target.closest<HTMLElement>("[data-tip]") : null;
      if (!target) {
        if (activeElRef.current || isVisibleRef.current) hide(true);
        return;
      }
      if (target === activeElRef.current) return;

      cancelTimer();
      const isWarm = isVisibleRef.current || performance.now() <= warmUntilRef.current;
      activeElRef.current = target;
      const text = target.getAttribute("data-tip") ?? "";
      if (!text) {
        hide(isWarm);
        return;
      }

      if (isWarm) {
        showForTarget(target, true);
        return;
      }

      timerRef.current = window.setTimeout(() => {
        timerRef.current = null;
        if (activeElRef.current !== target) return;
        showForTarget(target, false);
      }, INITIAL_DELAY_MS);
    };

    const onHardClear = () => hide(false);

    document.addEventListener("mouseover", onMouseOver);
    document.addEventListener("mousedown", onHardClear);
    document.documentElement.addEventListener("mouseleave", onHardClear);
    window.addEventListener("blur", onHardClear);
    window.addEventListener("scroll", onHardClear, true);
    return () => {
      hide(false);
      document.removeEventListener("mouseover", onMouseOver);
      document.removeEventListener("mousedown", onHardClear);
      document.documentElement.removeEventListener("mouseleave", onHardClear);
      window.removeEventListener("blur", onHardClear);
      window.removeEventListener("scroll", onHardClear, true);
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
      className={`studio-tooltip placement-${tip.placement}${tip.instant ? " instant" : ""}`}
      style={{
        left: pos.left,
        top: pos.top,
        maxWidth: `min(360px, calc(100vw - ${VIEWPORT_PAD * 2}px))`,
        whiteSpace: "normal",
        overflowWrap: "break-word",
        lineHeight: 1.38,
        visibility: pos.ready ? "visible" : "hidden",
      }}
    >
      <span>{tip.text}</span>
      {tip.kbd && (
        <kbd className="studio-tooltip-kbd" style={{ flexShrink: 0 }}>
          {tip.kbd}
        </kbd>
      )}
    </div>
  );
};
