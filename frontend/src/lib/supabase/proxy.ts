import { createServerClient } from "@supabase/ssr";
import type { CookieOptions } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

export async function refreshSupabaseSession(request: NextRequest) {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const publishableKey = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;

  const pathname = request.nextUrl.pathname;
  const isProtected = pathname.startsWith("/dashboard") || pathname === "/import" || pathname.startsWith("/import/") || pathname === "/cmr" || pathname.startsWith("/cmr/");
  if (!url || !publishableKey) {
    if (isProtected) {
      return NextResponse.redirect(new URL("/login", request.url));
    }
    return NextResponse.next({ request });
  }

  const responseCookies: Array<{ name: string; value: string; options: CookieOptions }> = [];
  const supabase = createServerClient(url, publishableKey, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        cookiesToSet.forEach(({ name, value, options }) => responseCookies.push({ name, value, options }));
      },
    },
  });

  let user = null;
  let authUnavailable = false;
  try {
    const { data, error } = await supabase.auth.getUser();
    if (error && (error.name === "AuthRetryableFetchError" || error.status === 0 || (error.status ?? 0) >= 500)) {
      authUnavailable = true;
    } else {
      user = data.user;
    }
  } catch {
    authUnavailable = true;
  }

  const requestHeaders = new Headers(request.headers);
  requestHeaders.delete("x-rice-mill-user-id");
  requestHeaders.delete("x-rice-mill-user-email");
  if (user) {
    requestHeaders.set("x-rice-mill-user-id", user.id);
    requestHeaders.set("x-rice-mill-user-email", encodeURIComponent(user.email ?? ""));
  }

  function finalize(response: NextResponse) {
    responseCookies.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
    return response;
  }

  if (isProtected && !user) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", pathname);
    if (authUnavailable) {
      loginUrl.searchParams.set("error", "service-unavailable");
    }
    return finalize(NextResponse.redirect(loginUrl));
  }

  if (pathname === "/login" && user) {
    return finalize(NextResponse.redirect(new URL("/import", request.url)));
  }

  return finalize(NextResponse.next({ request: { headers: requestHeaders } }));
}
