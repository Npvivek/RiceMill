import { redirect } from "next/navigation";
import { headers } from "next/headers";
import { DashboardShell, emailFromProxyHeader } from "@/components/dashboard/dashboard-shell";

export default async function DashboardLayout({ children }: { children: React.ReactNode }) {
  const requestHeaders = await headers();
  const userId = requestHeaders.get("x-rice-mill-user-id");
  const userEmail = requestHeaders.get("x-rice-mill-user-email");

  if (!userId) redirect("/login");
  return <DashboardShell email={emailFromProxyHeader(userEmail)}>{children}</DashboardShell>;
}
