import { createContext, useContext } from "react";

export type AuthEditing = { setEditing: (editing: boolean) => void };

/** Lets the signed-out screens collapse their brand header while a form field
 * has focus (the keyboard is up), so the sheet fills the visible area. */
export const AuthEditingContext = createContext<AuthEditing | null>(null);

export function useAuthEditing() {
  return useContext(AuthEditingContext);
}
