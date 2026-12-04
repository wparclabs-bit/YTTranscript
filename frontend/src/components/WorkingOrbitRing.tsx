type WorkingOrbitRingProps = {
  active: boolean;
  size?: number;
  className?: string;
};

/** Extra diameter of the orbit ring around the inner status circle. */
const RING_DELTA = 8;
/** Stroke width in px; kept in sync with `.working-orbit-ring__arc` in index.css. */
const STROKE_WIDTH = 2.5;
/** Visible arc length as a fraction of the circumference (30-35% reads as a spinner). */
const ARC_FRACTION = 0.32;

/**
 * Decorative orbiting ring for an active status circle.
 *
 * The ring is absolutely positioned, so showing/hiding it never affects
 * layout. The parent must be `relative` and exactly `size` px square; the
 * inner circle stays static and is never rotated by this component.
 *
 * Geometry: the SVG viewport is `size + RING_DELTA` px so one CSS px equals
 * one viewBox unit and the stroke stays a true 2.5px. The dash pattern is
 * computed from `2 * PI * r`, leaving the remainder empty, so exactly
 * `ARC_FRACTION` of the ring is painted.
 */
export function WorkingOrbitRing({ active, size = 32, className = "" }: WorkingOrbitRingProps) {
  const ringSize = size + RING_DELTA;
  const center = ringSize / 2;
  const radius = center - STROKE_WIDTH / 2 - 0.25;
  const circumference = 2 * Math.PI * radius;
  const arcLength = circumference * ARC_FRACTION;

  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox={`0 0 ${ringSize} ${ringSize}`}
      style={{
        left: -(RING_DELTA / 2),
        top: -(RING_DELTA / 2),
        width: ringSize,
        height: ringSize,
      }}
      className={`working-orbit-ring pointer-events-none absolute ${
        active ? "working-orbit-ring--active" : ""
      } ${className}`}
    >
      <circle
        className="working-orbit-ring__track"
        cx={center}
        cy={center}
        r={radius}
        fill="none"
        strokeWidth={STROKE_WIDTH}
      />
      <circle
        className="working-orbit-ring__arc"
        cx={center}
        cy={center}
        r={radius}
        fill="none"
        strokeWidth={STROKE_WIDTH}
        strokeLinecap="round"
        strokeDasharray={`${arcLength} ${circumference - arcLength}`}
        strokeDashoffset={0}
      />
    </svg>
  );
}
