import { useRef } from "react";

interface ResizeHandleProps {
  /** Called with the horizontal pointer delta (px) on each move while dragging. */
  onResize: (deltaX: number) => void;
  /** Called when a drag starts / ends, so the shell can suppress transitions. */
  onResizingChange: (resizing: boolean) => void;
  ariaLabel: string;
}

/**
 * A thin vertical drag handle for resizing an adjacent column. Uses pointer
 * capture so the drag keeps tracking even when the cursor leaves the handle.
 */
export function ResizeHandle({ onResize, onResizingChange, ariaLabel }: ResizeHandleProps) {
  const dragging = useRef(false);
  const lastX = useRef(0);

  const handlePointerDown = (e: React.PointerEvent) => {
    dragging.current = true;
    lastX.current = e.clientX;
    e.currentTarget.setPointerCapture(e.pointerId);
    onResizingChange(true);
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    if (!dragging.current) return;
    const dx = e.clientX - lastX.current;
    lastX.current = e.clientX;
    if (dx !== 0) onResize(dx);
  };

  const endDrag = (e: React.PointerEvent) => {
    if (!dragging.current) return;
    dragging.current = false;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    onResizingChange(false);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={ariaLabel}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      className="relative z-30 -mx-0.5 w-1 shrink-0 cursor-col-resize touch-none bg-transparent transition-colors hover:bg-primary/30 active:bg-primary/50"
    />
  );
}
