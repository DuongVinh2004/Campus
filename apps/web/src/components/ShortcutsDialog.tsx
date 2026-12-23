"use client";

import React, { useState } from "react";
import { X } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { IconButton } from "@/components/shared/IconButton";
import { useT, type MessageKey } from "@/lib/i18n";
import { setShortcutsOn, shortcutsOn } from "@/lib/shortcuts";

/** Each line: the keys pressed together, another key that does the same if there is one, and what happens. */
const GROUPS: { page?: string; title: MessageKey; keys: [string[], MessageKey, string?][] }[] = [
  { title: "keys.everywhere", keys: [[["Ctrl", "K"], "keys.search", "/"], [["["], "keys.menu"], [["?"], "keys.help"]] },
  { page: "schedule", title: "week.1", keys: [[["←"], "keys.weekBack"], [["→"], "keys.weekNext"], [["T"], "keys.weekNow"]] },
  { page: "staff", title: "nav.staffQueue", keys: [[["J"], "keys.next"], [["K"], "keys.previous"], [["R"], "keys.reply"]] },
  { page: "tickets", title: "nav.myTickets", keys: [[["J"], "keys.next"], [["K"], "keys.previous"]] },
];

/** The keys that work, page by page, and the switch that turns the single-key ones off. */
export function ShortcutsDialog({ open, onClose, pages }: { open: boolean; onClose: () => void; pages: string[] }) {
  const t = useT();
  const [on, setOn] = useState(shortcutsOn);
  return (
    <AccessibleDialog open={open} onClose={onClose} labelledBy="shortcuts-title" className="campus-sheet">
      <div className="campus-sheet-head">
        <h2 id="shortcuts-title">{t("keys.title")}</h2>
        <IconButton label={t("inbox.close")} icon={<X size={20} />} onClick={onClose} />
      </div>
      <div className="campus-keys">
        {GROUPS.filter(group => !group.page || pages.includes(group.page)).map(group => (
          <section key={group.title}>
            <h3>{t(group.title)}</h3>
            <dl>
              {group.keys.map(([keys, text, other]) => (
                <div key={keys.join()}>
                  <dt>{keys.map(key => <kbd key={key}>{key}</kbd>)}{other && <><span>{t("keys.or")}</span><kbd>{other}</kbd></>}</dt>
                  <dd>{t(text)}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
        <label className="campus-keys-switch">
          <span>{t("keys.single")}<small>{t("keys.singleHint")}</small></span>
          <input type="checkbox" role="switch" className="campus-switch" checked={on} onChange={event => { setOn(event.target.checked); setShortcutsOn(event.target.checked); }} />
        </label>
      </div>
    </AccessibleDialog>
  );
}
