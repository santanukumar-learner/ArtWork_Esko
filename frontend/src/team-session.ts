import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { teams } from "@/teams";
import type { Team } from "@/types";

export async function hasTeamSession(team: Team) {
  const cookie = (await cookies()).get(`artworkiq_${team}_session`);
  if (!cookie || !/^[A-Za-z0-9_-]{43}$/.test(cookie.value)) return false;
  const backend = (process.env.ARTWORKIQ_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  try {
    const response = await fetch(`${backend}/api/auth/${team}/session`, {
      cache: "no-store",
      headers: { cookie: `${cookie.name}=${cookie.value}` },
      signal: AbortSignal.timeout(5000),
    });
    return response.ok;
  } catch {
    return false;
  }
}

export async function requireTeam(team: Team, query = "") {
  if (!(await hasTeamSession(team))) redirect(teams[team].login + query);
}
