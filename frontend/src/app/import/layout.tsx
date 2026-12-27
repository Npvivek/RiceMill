import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { DashboardShell, emailFromProxyHeader } from "@/components/dashboard/dashboard-shell";

export default async function ImportLayout({ children }: { children: React.ReactNode }) {
  const requestHeaders = await headers();
  if (!requestHeaders.get("x-rice-mill-user-id")) redirect("/login?next=/import");
  const email = emailFromProxyHeader(requestHeaders.get("x-rice-mill-user-email"));
  return <DashboardShell email={email}>{children}</DashboardShell>;
}
