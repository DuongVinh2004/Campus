"use client";

import Link from "next/link";
import { usePageOpen } from "@/lib/features";

/**
 * A link to one of our own pages. While the switch of that page is off there is nothing behind it, so no link is drawn; `plain` keeps
 * the words, for a link inside a sentence, a title or a row that says something by itself.
 */
export default function PageLink({ plain = false, ...props }: React.ComponentProps<typeof Link> & { plain?: boolean }) {
  const open = usePageOpen();
  if (typeof props.href === "string" && !open(props.href)) return plain ? <span className={props.className}>{props.children}</span> : null;
  return <Link {...props} />;
}
