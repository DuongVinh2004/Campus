"use client";

import { createContext, useContext } from "react";

/**
 * The signed-in person as the app shell knows it, for sections that only some roles may use.
 * `null` means no shell supplied it (tests, legacy builds): such a section falls back to asking the API.
 * `loaded: false` means the shell is still reading `/v1/users/me`: wait instead of calling a role-gated endpoint.
 */
export interface ShellActor {
  loaded: boolean;
  roles: readonly string[];
}

export const ShellActorContext = createContext<ShellActor | null>(null);

export function useShellActor(): ShellActor | null {
  return useContext(ShellActorContext);
}

/** True or false once the shell knows the roles; undefined while unknown (no shell, or still loading). */
export function shellAllows(actor: ShellActor | null, roles: readonly string[]): boolean | undefined {
  if (!actor || !actor.loaded) return undefined;
  return actor.roles.some((role) => roles.includes(role));
}

/** The role the app shell shows the page for ("student", "lecturer", "staff", "admin", "contributor", "guest"); null outside a shell. */
export const ShellRoleContext = createContext<string | null>(null);

export function useShellRole(): string | null {
  return useContext(ShellRoleContext);
}
