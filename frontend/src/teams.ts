import type { Team } from "@/types";

export const teams = {
  product: {
    name: "Product Team",
    dashboard: "/product",
    login: "/product/login",
    signup: "/product/signup",
    description: "Submit artwork and change requests. Review briefs and download checked proofs.",
  },
  design: {
    name: "Design Team",
    dashboard: "/design",
    login: "/design/login",
    signup: "/design/signup",
    description: "Review artwork requests, send briefs for approval, and verify revised proofs.",
  },
} as const satisfies Record<Team, { name: string; dashboard: string; login: string; signup: string; description: string }>;

export function designProjectQuery(value: string | string[] | null | undefined) {
  return typeof value === "string" && /^[a-f0-9]{32}$/.test(value) ? `?project=${value}` : "";
}
