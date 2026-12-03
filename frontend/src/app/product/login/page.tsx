import { redirect } from "next/navigation";
import { TeamLogin } from "@/components/team-login";
import { hasTeamSession } from "@/team-session";
import { teams } from "@/teams";

export const metadata = { title: "Product Team sign-in | ArtworkIQ" };

export default async function ProductLogin() {
  if (await hasTeamSession("product")) redirect(teams.product.dashboard);
  return <TeamLogin team="product" />;
}
