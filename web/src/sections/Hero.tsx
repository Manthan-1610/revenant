import type { CSSProperties, ReactNode } from "react";
import { heroSub } from "../lib";
import type { Graveyard } from "../types";

// Decorative backgrounds ported from the Design_Reference (docs/design/graveyard-redesign.html).
// Purple tints, star white, the moon's lavender-grey gradient and the stone greys are decorative
// colours allowed by Req 5.1.
const HERO_BG: CSSProperties = {
  background:
    "radial-gradient(900px 500px at 78% 8%, rgba(124,58,237,.28), transparent 60%)," +
    "radial-gradient(700px 400px at 10% 30%, rgba(76,29,149,.22), transparent 60%)," +
    "linear-gradient(180deg, #0b0816 0%, var(--color-night) 100%)",
};

const STARS: CSSProperties = {
  backgroundImage: [
    "radial-gradient(1px 1px at 12% 18%, #fff8, transparent)",
    "radial-gradient(1px 1px at 32% 8%, #fff6, transparent)",
    "radial-gradient(1.5px 1.5px at 58% 22%, #fff9, transparent)",
    "radial-gradient(1px 1px at 72% 12%, #fff5, transparent)",
    "radial-gradient(1px 1px at 86% 34%, #fff7, transparent)",
    "radial-gradient(1px 1px at 44% 40%, #fff4, transparent)",
    "radial-gradient(1.5px 1.5px at 22% 46%, #fff6, transparent)",
    "radial-gradient(1px 1px at 92% 6%, #fff8, transparent)",
  ].join(","),
  opacity: 0.8,
};

const MOON: CSSProperties = {
  background: "radial-gradient(circle at 38% 36%, #f4f1ff, #cfc6ea 55%, #9c90c4)",
  boxShadow: "0 0 60px 18px rgba(196,181,253,.25), 0 0 160px 60px rgba(124,58,237,.18)",
  opacity: 0.92,
};

const NOISE =
  "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='200' height='200'>" +
  "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/>" +
  "<feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .09 0'/></filter>" +
  "<rect width='100%' height='100%' filter='url(%23n)'/></svg>\")";

const TOMB: CSSProperties = {
  background: `${NOISE}, radial-gradient(120% 80% at 30% 10%, #57516a 0%, #3a3549 40%, #262230 75%, #1b1823 100%)`,
  boxShadow:
    "inset 0 2px 0 rgba(255,255,255,.12), inset 0 -40px 60px rgba(0,0,0,.45)," +
    "inset 10px 0 30px rgba(255,255,255,.03), 0 40px 80px -20px rgba(0,0,0,.9)",
};

const TOMB_INNER: CSSProperties = {
  border: "1px solid rgba(255,255,255,.06)",
  boxShadow: "inset 0 0 0 1px rgba(0,0,0,.25)",
};

const ENGRAVE: CSSProperties = {
  color: "#16131d",
  textShadow: "0 1px 0 rgba(255,255,255,.16), 0 -1px 0 rgba(0,0,0,.4)",
};

const CRACK: CSSProperties = {
  filter: "drop-shadow(0 0 6px var(--color-ecto)) drop-shadow(0 0 14px var(--color-ecto))",
};

const FOG: CSSProperties = {
  background:
    "radial-gradient(60% 100% at 30% 100%, rgba(196,181,253,.16), transparent 70%)," +
    "radial-gradient(50% 90% at 75% 100%, rgba(167,139,250,.13), transparent 70%)",
};

const BTN =
  "inline-flex items-center gap-2 rounded-[10px] border px-[18px] py-3 text-[15px] leading-none font-semibold no-underline";

// Hero status card (Req 3.5, 3.6): 12 px radius card. Alive only when the Haunt status is
// `alive` and the Alive_Log status is `ALIVE`; otherwise the Haunt status in amber, no dot.
function StatusCard({ doc }: { doc: Graveyard }) {
  const { haunt, tombstone } = doc;
  const { alive } = haunt;
  if (haunt.status !== "alive" || alive.status !== "ALIVE") {
    return (
      <div className="inline-flex max-w-[560px] rounded-xl border border-pumpkin/35 bg-pumpkin/[0.07] px-4 py-3 text-sm">
        <span className="font-mono font-semibold tracking-[0.06em] text-pumpkin">{haunt.status}</span>
      </div>
    );
  }
  const unmodified = alive.library_unmodified === true ? "unmodified " : "";
  return (
    <div className="inline-flex max-w-[560px] flex-wrap items-center gap-x-2.5 gap-y-1.5 rounded-xl border border-ecto/35 bg-ecto/[0.07] px-4 py-3 text-sm">
      <span
        aria-hidden="true"
        className="dot h-[9px] w-[9px] shrink-0 rounded-full bg-ecto shadow-[0_0_12px_var(--color-ecto)]"
      />
      {/* Text stays "ALIVE again" (Req 3.5); the mock's capitals come from CSS only. */}
      <b className="font-mono font-semibold tracking-[0.06em] text-ecto uppercase">ALIVE again</b>
      <span className="min-w-0 break-words">
        The {unmodified}
        <span className="font-mono">{alive.library ?? "—"}</span> client got {alive.rows ?? "—"} rows
        back from <span className="font-mono">{tombstone.hosts[0]}</span>.
      </span>
      <a href="#try-it" className="text-ghost underline-offset-2 hover:underline">
        Try it ↓
      </a>
    </div>
  );
}

// Host chips (Req 3.4): every tombstone host struck through, in tombstone order, then the archive range.
function HostChips({ doc }: { doc: Graveyard }) {
  const chip =
    "rounded-full border border-line-2 bg-[rgba(13,10,22,0.8)] px-2.5 py-[7px] font-mono text-xs leading-none font-medium text-muted";
  return (
    <ul className="relative z-[5] mt-4 mb-6 flex flex-wrap gap-2 min-[900px]:mb-[120px]">
      {doc.tombstone.hosts.map((host) => (
        <li key={host} className={`${chip} break-all`}>
          <s className="text-faint">{host}</s>
        </li>
      ))}
      <li className={chip}>
        archived {doc.exhume.oldest} → {doc.exhume.newest}
      </li>
    </ul>
  );
}

// The tombstone (Req 3.4): noise-textured stone, inner border, engraved text and the green crack.
function TombstoneScene({ doc }: { doc: Graveyard }) {
  const { tombstone, exhume } = doc;
  return (
    <div className="relative mb-6 flex min-h-[440px] items-end justify-center">
      <div
        className="relative z-[2] h-[400px] w-[310px] max-w-full rounded-t-[155px] rounded-b-[10px] px-[26px] pt-[62px] text-center"
        style={TOMB}
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-[14px] rounded-t-[141px] rounded-b-[4px]"
          style={TOMB_INNER}
        />
        <div className="relative">
          <p className="m-0 font-display text-[44px] leading-none font-black tracking-[0.14em]" style={ENGRAVE}>
            R.I.P.
          </p>
          <p
            className="mt-4 mb-2 font-display text-[19px] leading-[1.25] font-bold tracking-[0.06em] break-words"
            style={ENGRAVE}
          >
            {tombstone.name}
          </p>
          <p className="m-0 font-mono text-[13px] leading-[1.4] font-semibold tracking-[0.08em]" style={ENGRAVE}>
            {exhume.oldest} — {tombstone.died}
          </p>
          <p className="mt-[18px] mb-0 text-[13px] leading-normal font-medium italic opacity-95" style={ENGRAVE}>
            “Here lies table.csv. <br />
            It returned rows, newest first.”
          </p>
        </div>
        <svg
          aria-hidden="true"
          focusable="false"
          viewBox="0 0 310 400"
          className="pointer-events-none absolute top-0 left-0 h-full w-full"
        >
          <g fill="none" stroke="var(--color-ecto)" strokeWidth={2} style={CRACK}>
            <path d="M92 400 L100 372 L86 348 L104 322 L96 304" />
            <path d="M86 348 L66 336" />
          </g>
        </svg>
      </div>
    </div>
  );
}

// Kicker and the page's only h1 (Req 3.20, 3.24). Shared with the loading and failure state (Req 3.2).
export function HeroHeading() {
  return (
    <>
      <p className="m-0 font-mono text-xs leading-none font-semibold tracking-[0.22em] text-ghost uppercase">
        Kiroween 2026 · Resurrection
      </p>
      <h1 className="mt-4 mb-[18px] font-display text-[clamp(36px,5.4vw,64px)] leading-[1.04] font-black tracking-[0.02em]">
        A dead API,
        <br />
        <span className="text-ecto [text-shadow:0_0_28px_var(--color-ecto-glow)]">back from the grave.</span>
      </h1>
    </>
  );
}

// Loading and failure state (Req 3.2): the hero kicker and headline on the hero background, then
// `children` (the loading line or the error message) in place of every other section.
export function HeroFallback({ children }: { children: ReactNode }) {
  return (
    <header id="top" className="relative isolate overflow-hidden pt-[104px] pb-16 min-[900px]:pt-[72px]" style={HERO_BG}>
      <div aria-hidden="true" className="absolute inset-0" style={STARS} />
      <div className="relative mx-auto max-w-[1120px] px-5">
        <HeroHeading />
        {children}
      </div>
    </header>
  );
}

// Hero (Req 3.4–3.6, 3.20): stars, moon, kicker, the page's only h1, sub-copy, calls to action,
// status card, host chips and the tombstone scene with ground and drifting fog.
export default function Hero({ doc }: { doc: Graveyard }) {
  return (
    <header
      id="top"
      className="relative isolate overflow-hidden pt-[104px] min-[900px]:pt-[72px]"
      style={HERO_BG}
    >
      <div aria-hidden="true" className="absolute inset-0" style={STARS} />
      <div
        aria-hidden="true"
        className="absolute top-5 right-5 h-16 w-16 rounded-full min-[900px]:top-14 min-[900px]:right-[9%] min-[900px]:h-[120px] min-[900px]:w-[120px]"
        style={MOON}
      />
      <div className="relative mx-auto grid max-w-[1120px] items-end gap-10 px-5 min-[900px]:grid-cols-[1.1fr_0.9fr]">
        <div className="min-w-0">
          <HeroHeading />
          <p className="mt-0 mb-7 max-w-[560px] text-base text-[#cfcade] md:text-[18px]">{heroSub(doc)}</p>
          <div className="mb-7 flex flex-wrap gap-3">
            <a
              href="#try-it"
              className={`${BTN} border-transparent bg-ecto text-[#05200f] shadow-[inset_0_0_0_1px_#6ee7a0,0_8px_30px_-8px_var(--color-ecto-glow)]`}
            >
              Call the resurrected API →
            </a>
            <a href="#kiro" className={`${BTN} border-line-2 bg-ghost/[0.06] text-text`}>
              How Kiro built it
            </a>
          </div>
          <StatusCard doc={doc} />
          <HostChips doc={doc} />
        </div>
        <TombstoneScene doc={doc} />
      </div>
      <svg
        aria-hidden="true"
        focusable="false"
        viewBox="0 0 1200 110"
        preserveAspectRatio="none"
        className="absolute right-0 bottom-0 left-0 z-[3] block h-[110px] w-full"
      >
        <path d="M0 70 Q150 40 300 62 T600 56 T900 64 T1200 50 V110 H0Z" fill="#0d0a16" />
        <path d="M0 86 Q200 64 400 82 T800 78 T1200 76 V110 H0Z" fill="#07060c" />
      </svg>
      <div
        aria-hidden="true"
        className="fog pointer-events-none absolute right-[-10%] bottom-0 left-[-10%] z-[4] h-[200px]"
        style={FOG}
      />
    </header>
  );
}
