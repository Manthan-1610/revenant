import type { ReactNode } from "react";

// Inline SVG icons copied from the Design_Reference (docs/design/graveyard-redesign.html).
// All decorative: aria-hidden, fill none, viewBox 0 0 24 24 (Req 3.7, 3.24). Every icon but
// TombMark strokes with currentColor, so the parent sets its colour. No icon library.

type IconProps = { className?: string; strokeWidth?: number };

function Icon({
  className,
  strokeWidth = 1.8,
  children,
}: IconProps & { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      aria-hidden="true"
      focusable="false"
      className={className}
    >
      {children}
    </svg>
  );
}

/** The nav mark and favicon: purple tombstone outline with a green cross (Req 5.1, 5.7). */
export function TombMark({ className, strokeWidth = 1.8 }: IconProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="#a78bfa"
      strokeWidth={strokeWidth}
      aria-hidden="true"
      focusable="false"
      className={className}
    >
      <path d="M6 21V10a6 6 0 0 1 12 0v11" />
      <path d="M4 21h16" />
      <path d="M12 8v6M9.5 10.5h5" stroke="#4ade80" />
    </svg>
  );
}

/** Exhume. */
export function Shovel(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M14 4l6 6M17 7l-9 9" />
      <path d="M8 16l-4 4M5 13l6 6" />
    </Icon>
  );
}

/** Autopsy. */
export function Scalpel(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 20L15 9l3 3L7 23z" transform="translate(0 -3)" />
      <path d="M15 6l3-3 3 3-3 3" />
    </Icon>
  );
}

/** Reanimate, and the proof connector. */
export function Bolt(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M13 2L4 14h7l-1 8 9-12h-7z" />
    </Icon>
  );
}

/** Pulse. */
export function Heartbeat(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M2 12h5l2-6 4 12 2-6h7" />
    </Icon>
  );
}

/** Haunt. */
export function Ghost(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M6 21V11a6 6 0 0 1 12 0v10l-2-2-2 2-2-2-2 2-2-2z" />
      <circle cx="10" cy="11" r="1" />
      <circle cx="14" cy="11" r="1" />
    </Icon>
  );
}

/** Kiro card: spec-driven stages. */
export function Doc(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M7 3h7l5 5v13H7z" />
      <path d="M14 3v5h5M10 13h6M10 17h6" />
    </Icon>
  );
}

/** Kiro card: steering. */
export function Clock(props: IconProps) {
  return (
    <Icon {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 3" />
    </Icon>
  );
}

/** Kiro card: agent hooks. */
export function Loop(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 12a8 8 0 0 1 14-5M20 12a8 8 0 0 1-14 5" />
      <path d="M18 3v4h-4M6 21v-4h4" />
    </Icon>
  );
}

/** Kiro card: headless rebuild. */
export function Prompt(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 6l6 6-6 6M12 18h8" />
    </Icon>
  );
}
