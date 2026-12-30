import type { NextRequest } from "next/server";
import { refreshSupabaseSession } from "@/lib/supabase/proxy";

export async function proxy(request: NextRequest) {
  return refreshSupabaseSession(request);
}

export const config = {
  matcher: ["/dashboard/:path*", "/import", "/import/:path*", "/cmr", "/cmr/:path*", "/login", "/forgot-passcode", "/reset-passcode"],
};
