import type { Team } from "@/types";

export const teams = {
  product: {
    name: "Product Team",
    dashboard: "/product",
    login: "/product/login",
    signup: "/product/signup",
    description: "Submit packaging artwork and change requests. Approve revision briefs and download checked proofs.",
  },
  design: {
    name: "Design Team",
    dashboard: "/design",
    login: "/design/login",
    signup: "/design/signup",
    description: "Turn packaging change requests into revision briefs, route them for approval, and verify revised proofs.",
  },
} as const satisfies Record<Team, { name: string; dashboard: string; login: string; signup: string; description: string }>;

export function designProjectQuery(value: string | string[] | null | undefined) {
  return typeof value === "string" && /^[a-f0-9]{32}$/.test(value) ? `?project=${value}` : "";
}
