import { Fragment } from "react";

/** A class, case, room or student code: never broken at its hyphens, and copied exactly as it is written. A place of several words breaks between them only. */
export function Code({ children }: { children: string | null | undefined }) {
  return children?.split(" ").map((word, index) => <Fragment key={index}>{index > 0 && " "}<span className="campus-code">{word}</span></Fragment>);
}
