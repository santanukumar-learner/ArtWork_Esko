import { redirect } from "next/navigation";
import { TeamLogin } from "@/components/team-login";
import { hasTeamSession } from "@/team-session";
import { teams } from "@/teams";

export const metadata = { title: "Product Team sign-up | ArtworkIQ" };

export default async function ProductSignup() {
  if (await hasTeamSession("product")) redirect(teams.product.dashboard);
  return <TeamLogin team="product" mode="signup" />;
}
