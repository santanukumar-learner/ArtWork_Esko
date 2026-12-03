import { notFound } from "next/navigation";
import { ProductRequest } from "@/components/product-request";
import { requireTeam } from "@/team-session";

export const metadata = { title: "Review artwork request | ArtworkIQ" };

export default async function ProductRequestPage({ params }: { params: Promise<{ projectId: string }> }) {
  await requireTeam("product");
  const { projectId } = await params;
  if (!/^[a-f0-9]{32}$/.test(projectId)) notFound();
  return <ProductRequest key={projectId} projectId={projectId} />;
}
