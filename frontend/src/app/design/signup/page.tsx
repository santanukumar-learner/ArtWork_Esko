import { redirect } from "next/navigation";
import { TeamLogin } from "@/components/team-login";
import { hasTeamSession } from "@/team-session";
import { designProjectQuery, teams } from "@/teams";

export const metadata = { title: "Design Team sign-up | ArtworkIQ" };

export default async function DesignSignup({ searchParams }: { searchParams: Promise<{ project?: string | string[] }> }) {
  const query = designProjectQuery((await searchParams).project);
  if (await hasTeamSession("design")) redirect(teams.design.dashboard + query);
  return <TeamLogin team="design" mode="signup" query={query} />;
}
