import { Fragment } from "react";

/** A class, case, room or student code: never broken at its hyphens, and copied exactly as it is written. A place of several words breaks between them only. */
export function Code({ children }: { children: string | null | undefined }) {
  return children?.split(" ").map((word, index) => <Fragment key={index}>{index > 0 && " "}<span className="campus-code">{word}</span></Fragment>);
}

/** A sentence written by the server that has codes in it (HS-2027-000010, IT3170-66IT1): the words are the same, the codes are not broken. */
export function KeepCodes({ text }: { text: string }) {
  return text.split(/(\(?\b[A-Z0-9]+(?:-[A-Z0-9]+)+\b\)?)/).map((part, index) => index % 2 ? <span key={index} className="campus-code">{part}</span> : part);
}
