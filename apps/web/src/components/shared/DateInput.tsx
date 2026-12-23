import React from "react";
import { useT } from "@/lib/i18n";
import { dayName, type Translate } from "@/lib/vn-date";

type Props = Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "value"> & { type?: "date" | "time" | "datetime-local"; value: string };

const dayText = (date: string, t: Translate) => date ? `${dayName(date, t)}/${date.slice(0, 4)}` : "";

/**
 * A date or time field that always reads the Vietnamese way. The browser writes a native field in its own language
 * ("12/22/2026", "08:00 AM"), so the value is drawn over it as "Thứ Ba 22/12/2026", "08:00" or "08:00, Thứ Ba 22/12/2026"
 * until the person edits it. It is still the native field underneath: same picker, same keyboard, same value. The drawn
 * text is generated content on a hidden element, so it never becomes part of the field's label.
 */
export function DateInput({ type = "date", value, ...rest }: Props) {
  const t = useT();
  const [date, time = ""] = type === "time" ? ["", value] : value.split("T");
  const text = [time.slice(0, 5), dayText(date, t)].filter(Boolean).join(", ");
  return (
    <span className="campus-date" data-filled={text !== "" || undefined}>
      <input type={type} value={value} {...rest} />
      <span aria-hidden="true" data-text={text || t(type === "time" ? "date.pickTime" : type === "date" ? "date.pickDay" : "date.pickDayTime")} />
    </span>
  );
}
