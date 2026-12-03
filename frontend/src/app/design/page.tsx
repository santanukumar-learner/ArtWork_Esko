import { DesignWorkspace } from "@/components/design-workspace";
import { requireTeam } from "@/team-session";
import { designProjectQuery } from "@/teams";

export const metadata = { title: "Design Team workspace | ArtworkIQ" };

export default async function DesignPage({ searchParams }: { searchParams: Promise<{ project?: string | string[] }> }) {
  await requireTeam("design", designProjectQuery((await searchParams).project));
  return <DesignWorkspace />;
}
