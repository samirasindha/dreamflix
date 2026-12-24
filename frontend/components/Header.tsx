"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "./AuthProvider";

export function Logo() {
  return (
    <Link href="/" className="logo" aria-label="DreamFlix home">
      <span className="logo-moon" aria-hidden />
      dreamflix
    </Link>
  );
}

export default function Header() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");

  // Search as you type, but only update the URL a moment after typing stops.
  useEffect(() => {
    if (pathname !== "/search" && q.trim() === "") return;
    const id = setTimeout(() => {
      const target = q.trim() ? `/search?q=${encodeURIComponent(q.trim())}` : "/search";
      router.replace(target);
    }, 250);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  return (
    <header className="header">
      <Logo />
      <nav className="nav">
        <Link href="/" className={pathname === "/" ? "active" : ""}>Home</Link>
        <Link href="/watchlist" className={pathname === "/watchlist" ? "active" : ""}>My list</Link>
        {user && (
          <Link href="/settings" className={pathname === "/settings" ? "active" : ""}>Assistant</Link>
        )}
      </nav>
      <form className="search" role="search" onSubmit={(e) => e.preventDefault()}>
        <input
          type="search"
          placeholder="Search titles and dreams"
          aria-label="Search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </form>
      <div className="account">
        {loading ? null : user ? (
          <>
            <span className="hello">Hi, {user.display_name || user.email.split("@")[0]}</span>
            <button
              className="btn ghost small"
              onClick={async () => {
                await logout();
                router.push("/");
              }}
            >
              Log out
            </button>
          </>
        ) : (
          <>
            <Link href="/login" className="btn ghost small">Log in</Link>
            <Link href="/signup" className="btn small">Sign up</Link>
          </>
        )}
      </div>
    </header>
  );
}
