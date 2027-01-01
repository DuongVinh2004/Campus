"use client";

import { createContext, useContext } from "react";
import { isSessionExpired } from "@/lib/api/session-message";
import { useT } from "@/lib/i18n";

/**
 * The signed-in person as the app shell knows it, for sections that only some roles may use.
 * `null` means no shell supplied it (tests, legacy builds): such a section falls back to asking the API.
 * `loaded: false` means the shell is still reading `/v1/users/me`: wait instead of calling a role-gated endpoint.
 */
export interface ShellActor {
  loaded: boolean;
  id?: string;
  roles: readonly string[];
  displayName?: string;
  /** Signed in with a temporary password: until it is changed the API opens nothing else. */
  mustChangePassword?: boolean;
  /** The account has to set up the second step of its sign-in first: until then the API opens nothing else. */
  mustSetUpSecondStep?: boolean;
  /** Nobody was signed in on this page yet: there is no session that could have ended. */
  visitor?: boolean;
}

export const ShellActorContext = createContext<ShellActor | null>(null);

export function useShellActor(): ShellActor | null {
  return useContext(ShellActorContext);
}

/** An error as it is told to this person: the server answers 401 to a visitor and to an ended session alike, but only the latter had one. */
export function useErrorWords(error: string | null | undefined): string | null | undefined {
  const t = useT();
  const visitor = useShellActor()?.visitor;
  return visitor && isSessionExpired(error) ? t("shell.signInFirst") : error;
}

/** True or false once the shell knows the roles; undefined while unknown (no shell, or still loading). */
export function shellAllows(actor: ShellActor | null, roles: readonly string[]): boolean | undefined {
  if (!actor || !actor.loaded) return undefined;
  return actor.roles.some((role) => roles.includes(role));
}

/**
 * Whether to call an endpoint only these roles may use: "wait" while the shell reads the account, "deny" once it knows
 * the account has none of them, otherwise "call" (also without a shell or without any role, where the API decides).
 */
export function roleGate(actor: ShellActor | null, roles: readonly string[]): "wait" | "deny" | "call" {
  if (actor && !actor.loaded) return "wait";
  return actor?.roles.length && !shellAllows(actor, roles) ? "deny" : "call";
}

/** The role the app shell shows the page for ("student", "lecturer", "staff", "admin", "contributor", "guest"); null outside a shell, and on the first page
 *  until it knows who is signed in. */
export const ShellRoleContext = createContext<string | null>(null);

export function useShellRole(): string | null {
  return useContext(ShellRoleContext);
}
