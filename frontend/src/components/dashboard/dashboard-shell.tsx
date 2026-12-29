import { Sidebar, MobileSidebar } from "@/components/dashboard/sidebar";
import { ThemeToggle } from "@/components/ui/theme-toggle";

export function emailFromProxyHeader(value: string | null): string {
  if (!value) return "Mill account";
  try {
    return decodeURIComponent(value) || "Mill account";
  } catch {
    return "Mill account";
  }
}

export function DashboardShell({ email, children }: { email: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-stone-50 dark:bg-gray-950">
      <Sidebar email={email} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-3 border-b border-amber-200 bg-white/95 px-4 backdrop-blur dark:border-amber-900/50 dark:bg-gray-900/95">
          <MobileSidebar email={email} />
          <span className="flex-1 text-sm font-medium text-gray-500 lg:hidden dark:text-gray-400">Mill accounts</span>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 md:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
