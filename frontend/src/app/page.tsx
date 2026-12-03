import { ArrowRight, FileSearch, MailPlus } from "lucide-react";
import { redirect } from "next/navigation";
import { TeamBrand } from "@/components/team-login";
import { designProjectQuery, teams } from "@/teams";

export default async function Home({ searchParams }: { searchParams: Promise<{ project?: string | string[] }> }) {
  const project = designProjectQuery((await searchParams).project);
  if (project) redirect(teams.design.dashboard + project);

  return <div className="team-entry">
    <header className="toolbar team-toolbar"><TeamBrand /></header>
    <main className="team-entry-main">
      <h1>Choose a workspace</h1>
      <p>Review packaging artwork from the first change request to the revised proof.</p>
      <div className="team-entry-grid">
        {(["product", "design"] as const).map((team) => {
          const info = teams[team];
          const Icon = team === "product" ? MailPlus : FileSearch;
          return <a key={team} className="white-panel team-tile" href={info.login}>
            <span className="team-tile-icon"><Icon size={25} aria-hidden="true" /></span>
            <h2>{info.name}</h2>
            <p>{info.description}</p>
            <span className="team-tile-action">Sign in<ArrowRight size={16} aria-hidden="true" /></span>
          </a>;
        })}
      </div>
    </main>
  </div>;
}
