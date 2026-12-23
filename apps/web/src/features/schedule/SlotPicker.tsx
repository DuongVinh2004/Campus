"use client";

import React, { useState } from "react";
import { Plus } from "lucide-react";

const STEP = 30; // minutes
export const clockOf = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

/**
 * The empty part of a day: pressing an hour starts an event there. A quicker way for the mouse only, so it is hidden from
 * assistive technology; "Thêm sự kiện" does the same for everyone.
 */
export function SlotPicker({ firstHour, hours, onPick }: { firstHour: number; hours: number; onPick: (minutes: number) => void }) {
  const [at, setAt] = useState<number | null>(null);
  const minutesAt = (event: React.MouseEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const passed = ((event.clientY - box.top) / box.height) * hours * 60;
    return firstHour * 60 + Math.min(hours * 60 - STEP, Math.max(0, Math.floor(passed / STEP) * STEP));
  };
  return (
    <div className="week-pick" aria-hidden="true" onMouseMove={event => setAt(minutesAt(event))} onMouseLeave={() => setAt(null)} onClick={event => onPick(minutesAt(event))}>
      {at !== null && <span style={{ "--from": at / 60 - firstHour } as React.CSSProperties}><Plus size={15} />{clockOf(at)}</span>}
    </div>
  );
}
