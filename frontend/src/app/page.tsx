import { ArrowRight, FileSearch, MailPlus } from "lucide-react";
import Image from "next/image";
import { redirect } from "next/navigation";
import { TeamBrand } from "@/components/team-login";
import { designProjectQuery, teams } from "@/teams";

export default async function Home({ searchParams }: { searchParams: Promise<{ project?: string | string[] }> }) {
  const project = designProjectQuery((await searchParams).project);
  if (project) redirect(teams.design.dashboard + project);

  return <div className="team-entry">
    <header className="toolbar team-toolbar"><TeamBrand /></header>
    <main className="team-entry-main">
      <section className="team-entry-intro" aria-labelledby="workspace-heading">
        <div>
          <h1 id="workspace-heading">Choose a workspace</h1>
          <p>Select your team to submit packaging artwork, approve changes, or verify proofs.</p>
        </div>
        <div className="team-entry-art">
          <Image src="/packaging-formats.webp" alt="" width={1120} height={1120}
            sizes="(max-width: 620px) 1px, (max-width: 1000px) 30vw, 285px" loading="eager" />
        </div>
      </section>
      <nav className="team-entry-grid" aria-label="Team workspaces">
        {(["product", "design"] as const).map((team) => {
          const info = teams[team];
          const Icon = team === "product" ? MailPlus : FileSearch;
          return <a key={team} className="white-panel team-tile" href={info.login}>
            <span className="team-tile-icon"><Icon size={25} aria-hidden="true" /></span>
            <h2>{info.name}</h2>
            <p>{info.description}</p>
            <span className="team-tile-action">Sign in to {info.name}<ArrowRight size={16} aria-hidden="true" /></span>
          </a>;
        })}
      </nav>
    </main>
  </div>;
}
