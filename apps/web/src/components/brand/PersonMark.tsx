import React from "react";
import { initials } from "@/components/AccountMenu";

/** The initials of a person beside the name, as in the account menu. One quiet colour for everyone: it helps the eye along a list and says nothing about the person. */
export function PersonMark({ name, large = false }: { name: string; large?: boolean }) {
  return <span className="person-mark" data-large={large || undefined} aria-hidden="true">{initials(name)}</span>;
}
