type WorkingOrbitRingProps = {
  active: boolean;
  size?: number;
  className?: string;
};

/** Extra diameter of the orbit ring around the inner status circle. */
const RING_DELTA = 8;

/**
 * Decorative orbiting ring for an active status circle.
 *
 * The ring is absolutely positioned, so showing/hiding it never affects
 * layout. The parent must be `relative` and exactly `size` px square; the
 * inner circle should stay static and is never rotated by this component.
 */
export function WorkingOrbitRing({ active, size = 32, className = "" }: WorkingOrbitRingProps) {
  const ringSize = size + RING_DELTA;
  const center = ringSize / 2;
  const radius = center - 1.5;
  const circumference = 2 * Math.PI * radius;
  const arcLength = circumference * 0.3;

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
        strokeWidth={2}
      />
      <circle
        className="working-orbit-ring__arc"
        cx={center}
        cy={center}
        r={radius}
        fill="none"
        strokeWidth={2}
        strokeLinecap="round"
        strokeDasharray={`${arcLength} ${circumference - arcLength}`}
      />
    </svg>
  );
}
