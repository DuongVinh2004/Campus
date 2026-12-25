import React from "react";

/** The tick that draws itself once when something of the reader's has really been sent. The words beside it say what happened. */
export function DoneMark({ size = 52 }: { size?: number }) {
  return <svg className="done-mark" width={size} height={size} viewBox="0 0 52 52" fill="none" aria-hidden="true">
    <circle cx="26" cy="26" r="24" className="done-mark-disc" />
    <path d="M16 27.2l6.9 6.9L36.4 19.6" className="done-mark-tick" pathLength={1} />
  </svg>;
}
