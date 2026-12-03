// Port of Aceternity UI's "Glowing Effect" (https://ui.aceternity.com/components/glowing-effect)
// — the cursor-tracking border glow from Cursor's website. Upstream is Tailwind +
// motion; this keeps its behavior and math but moves the styling to plain CSS
// (.glowing-effect in App.css), since this project has no Tailwind, and swaps the
// upstream rainbow for the four agent hues.
//
// How it works: a conic-gradient wedge, masked down to the card's 1–2px border ring,
// is rotated to point at the cursor. The angle eases toward its target with motion's
// animate(), so the light slides around the edge instead of snapping. It only lights
// while the pointer is near the card's rim — `inactiveZone` keeps it dark while the
// pointer sits in the middle of the content you're reading.
import { memo, useCallback, useEffect, useRef } from "react";
import { animate } from "motion/react";

const GlowingEffect = memo(function GlowingEffect({
  spread = 42,
  proximity = 48,
  inactiveZone = 0.55,
  movementDuration = 1.6,
  borderWidth = 2,
}) {
  const ref = useRef(null);
  const last = useRef({ x: 0, y: 0 });
  const frame = useRef(0);

  const handleMove = useCallback(
    (e) => {
      const el = ref.current;
      if (!el) return;
      cancelAnimationFrame(frame.current);
      frame.current = requestAnimationFrame(() => {
        const { left, top, width, height } = el.getBoundingClientRect();
        const x = e?.clientX ?? last.current.x;
        const y = e?.clientY ?? last.current.y;
        if (e) last.current = { x, y };

        const cx = left + width / 2;
        const cy = top + height / 2;
        if (Math.hypot(x - cx, y - cy) < 0.5 * Math.min(width, height) * inactiveZone) {
          el.style.setProperty("--active", "0");
          return;
        }
        const near =
          x > left - proximity && x < left + width + proximity && y > top - proximity && y < top + height + proximity;
        el.style.setProperty("--active", near ? "1" : "0");
        if (!near) return;

        const current = parseFloat(el.style.getPropertyValue("--start")) || 0;
        const target = (180 * Math.atan2(y - cy, x - cx)) / Math.PI + 90;
        const diff = ((target - current + 180) % 360) - 180;
        animate(current, current + diff, {
          duration: movementDuration,
          ease: [0.16, 1, 0.3, 1],
          onUpdate: (v) => el.style.setProperty("--start", String(v)),
        });
      });
    },
    [inactiveZone, proximity, movementDuration]
  );

  useEffect(() => {
    const onScroll = () => handleMove();
    window.addEventListener("scroll", onScroll, { passive: true, capture: true });
    document.body.addEventListener("pointermove", handleMove, { passive: true });
    return () => {
      cancelAnimationFrame(frame.current);
      window.removeEventListener("scroll", onScroll, { capture: true });
      document.body.removeEventListener("pointermove", handleMove);
    };
  }, [handleMove]);

  return (
    <div
      ref={ref}
      className="glowing-effect"
      aria-hidden="true"
      style={{ "--spread": spread, "--start": 0, "--active": 0, "--ge-border": `${borderWidth}px` }}
    />
  );
});

export default GlowingEffect;
