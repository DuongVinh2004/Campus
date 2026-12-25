import React, { useId, type ReactNode } from "react";

/**
 * The assistant's own figure: a small robot in an engineer's helmet, drawn here so it needs no file, no licence and no request.
 * It says how things stand (greeting, searching, nothing found, failed, done); it is never the only sign of it, so it is hidden from
 * screen readers and the words beside it carry the meaning.
 */
export type MascotPose = "hello" | "search" | "missing" | "error" | "done";

const INK = "#13213F", EYE = "#9CC8FF", SHELL = "#FFFFFF", EDGE = "#C9D7F7", SHADE = "#E6EDFC", BLUE = "#2250D3", DEEP = "#1A3DA6";

/** `onBrand`: a white helmet, for a blue surface where the blue one would disappear. */
function Helmet({ onBrand }: { onBrand?: boolean }) {
  return <>
    <path d="M45 53c0-21 15-35 35-35s35 14 35 35z" fill={onBrand ? SHELL : BLUE} />
    <path d="M91 19.6c14 4.3 24 16.5 24 33.4h-13c0-14-3-25.5-11-33.4z" fill={onBrand ? EDGE : DEEP} opacity=".55" />
    <path d="M72.5 22a7.5 7.5 0 0 1 15 0v31h-15z" fill="#6F96FA" />
    <rect x="38" y="49.5" width="84" height="9" rx="4.5" fill={onBrand ? EDGE : DEEP} />
  </>;
}

function Face({ pose }: { pose: MascotPose }) {
  const eyes: Record<MascotPose, ReactNode> = {
    hello: <><rect x="62" y="70" width="8" height="13" rx="4" /><rect x="90" y="70" width="8" height="13" rx="4" /></>,
    search: <><rect x="66" y="72" width="8" height="12" rx="4" /><rect x="94" y="72" width="8" height="12" rx="4" /></>,
    missing: <><circle cx="66" cy="76" r="4.5" /><circle cx="94" cy="76" r="4.5" /></>,
    error: <><rect x="60" y="75" width="13" height="4.5" rx="2.25" /><rect x="87" y="75" width="13" height="4.5" rx="2.25" /></>,
    done: <g fill="none" stroke={EYE} strokeWidth="4.5" strokeLinecap="round"><path d="M60 79c2-6 10-6 12 0" /><path d="M88 79c2-6 10-6 12 0" /></g>,
  };
  const mouth: Record<MascotPose, string> = {
    hello: "M74 88c3 3.5 9 3.5 12 0", search: "M79 89h8", missing: "M76 90c2.5-2 5.5-2 8 0", error: "M75 91c3-3 7-3 10 0", done: "M73 87c3 5 11 5 14 0",
  };
  return <>
    <g className="mascot-eyes" fill={EYE}>{eyes[pose]}</g>
    <path d={mouth[pose]} fill="none" stroke={EYE} strokeWidth="3" strokeLinecap="round" />
  </>;
}

function Head({ pose, onBrand }: { pose: MascotPose; onBrand?: boolean }) {
  const ear = onBrand ? "#6F96FA" : BLUE;
  return <>
    <rect x="36" y="67" width="11" height="21" rx="5.5" fill={ear} />
    <rect x="113" y="67" width="11" height="21" rx="5.5" fill={ear} />
    <rect x="42" y="46" width="76" height="58" rx="23" fill={SHELL} stroke={EDGE} strokeWidth="2" />
    <rect x="50" y="62" width="60" height="34" rx="15" fill={INK} />
    <Face pose={pose} />
    <Helmet onBrand={onBrand} />
  </>;
}

const limb = { fill: "none", stroke: EDGE, strokeWidth: 11, strokeLinecap: "round" as const };
const hand = { fill: SHELL, stroke: EDGE, strokeWidth: 2 };

const ARMS: Record<MascotPose, ReactNode> = {
  hello: <>
    <path d="M54 120c-9 3-13 9-13 16" {...limb} /><circle cx="41" cy="137" r="7.5" {...hand} />
    <g className="mascot-wave"><path d="M106 120c12-1 20-9 23-20" {...limb} /><circle cx="130" cy="97" r="8.5" {...hand} /></g>
  </>,
  search: <>
    <path d="M54 120c-9 3-13 9-13 16" {...limb} /><circle cx="41" cy="137" r="7.5" {...hand} />
    <g className="mascot-look">
      <path d="M106 121c8 3 14 2 19-3" {...limb} />
      <path d="M127 117l-6 11" stroke={DEEP} strokeWidth="6" strokeLinecap="round" />
      <circle cx="133" cy="103" r="14" fill="#E9F1FF" fillOpacity=".9" stroke={BLUE} strokeWidth="5" />
      <path d="M125.5 101a8 8 0 0 1 6-6" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      <circle cx="125" cy="119" r="7.5" {...hand} />
    </g>
  </>,
  missing: <>
    <path d="M54 120c-6 4-8 8-7 13" {...limb} /><path d="M106 120c6 4 8 8 7 13" {...limb} />
    <path d="M50 124h20l5 5h35a4 4 0 0 1 4 4v14a5 5 0 0 1-5 5H51a5 5 0 0 1-5-5v-19a4 4 0 0 1 4-4z" fill="#A9C0F8" />
    <path d="M46 134h68v13a5 5 0 0 1-5 5H51a5 5 0 0 1-5-5z" fill={BLUE} />
    <path d="M76 139a4.2 4.2 0 1 1 5.6 4c-1.2.5-1.6 1.2-1.6 2.2" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
    <circle cx="80" cy="148.7" r="1.7" fill="#fff" />
    <circle cx="47" cy="139" r="7" {...hand} /><circle cx="113" cy="139" r="7" {...hand} />
  </>,
  error: <>
    <path d="M54 120c-9 3-14 7-17 12" {...limb} /><path d="M106 120c9 3 14 7 17 12" {...limb} />
    <path d="M27 128c-9 1-14 7-19 17" fill="none" stroke={DEEP} strokeWidth="4" strokeLinecap="round" />
    <path d="M133 128c9 1 14 7 19 17" fill="none" stroke={DEEP} strokeWidth="4" strokeLinecap="round" />
    <rect x="25" y="121" width="15" height="14" rx="4" fill={BLUE} /><path d="M41 125h6M41 131h6" stroke={DEEP} strokeWidth="3" strokeLinecap="round" />
    <rect x="118" y="120" width="17" height="16" rx="5" fill={BLUE} /><path d="M118 125h4M118 131h4" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
    <circle cx="33" cy="138" r="7" {...hand} /><circle cx="127" cy="139" r="7" {...hand} />
  </>,
  done: <>
    <path d="M54 120c-9 3-13 9-13 16" {...limb} /><circle cx="41" cy="137" r="7.5" {...hand} />
    <path d="M106 120c10 1 16-3 20-9" {...limb} />
    <g className="mascot-pop"><circle cx="132" cy="99" r="16" fill="#15803D" /><path d="m124.5 99.5 5.2 5.3 10-11" fill="none" stroke="#fff" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" /></g>
    <circle cx="125" cy="113" r="7.5" {...hand} />
  </>,
};

export function Mascot({ pose = "hello", size = 120, onBrand, className = "" }: { pose?: MascotPose; size?: number; onBrand?: boolean; className?: string }) {
  const chest = useId();
  return <svg className={`mascot ${className}`} data-pose={pose} width={size} height={size} viewBox="0 0 160 160" aria-hidden="true" focusable="false">
    <defs><linearGradient id={chest} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={SHELL} /><stop offset="1" stopColor={SHADE} /></linearGradient></defs>
    <ellipse className="mascot-ground" cx="80" cy="154" rx="44" ry="4.5" />
    <g className="mascot-body">
      <rect x="72" y="99" width="16" height="12" fill={EDGE} />
      <path d="M52 126c0-11 8-19 19-19h18c11 0 19 8 19 19v20a7 7 0 0 1-7 7H59a7 7 0 0 1-7-7z" fill={`url(#${chest})`} stroke={EDGE} strokeWidth="2" />
      <path d="M66 119.5 80 113l14 6.5-14 6.5z" fill={BLUE} /><path d="M72 124.5v5.5c4.5 3.5 11.5 3.5 16 0v-5.5l-8 3.7z" fill={DEEP} />
      <g className="mascot-head"><Head pose={pose} onBrand={onBrand} /></g>
      {ARMS[pose]}
    </g>
  </svg>;
}

/** The face alone, for the place of an avatar: readable at 28 px. */
export function MascotHead({ size = 36, pose = "hello" }: { size?: number; pose?: MascotPose }) {
  return <svg className="mascot" data-pose={pose} width={size} height={size} viewBox="30 10 100 100" aria-hidden="true" focusable="false"><Head pose={pose} /></svg>;
}
