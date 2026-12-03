import { ProductWorkspace } from "@/components/product-workspace";
import { requireTeam } from "@/team-session";

export const metadata = { title: "Product Team workspace | ArtworkIQ" };

export default async function ProductPage() {
  await requireTeam("product");
  return <ProductWorkspace />;
}
