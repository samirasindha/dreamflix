"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "./AuthProvider";

export default function WatchlistButton({ slug, initial }: { slug: string; initial: boolean }) {
  const { user } = useAuth();
  const router = useRouter();
  const [on, setOn] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function toggle() {
    if (!user) {
      router.push(`/login?next=/title/${slug}`);
      return;
    }
    setBusy(true);
    setError("");
    const next = !on;
    setOn(next); // update right away, undo if the server says no
    try {
      await api(`/api/watchlist/${slug}`, { method: next ? "PUT" : "DELETE" });
    } catch (e) {
      setOn(!next);
      setError(e instanceof Error ? e.message : "Couldn't update your list.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button className={`btn ${on ? "ghost" : ""}`} onClick={toggle} disabled={busy} aria-pressed={on}>
        {on ? "✓ On my list" : "+ My list"}
      </button>
      {error && <p className="error">{error}</p>}
    </>
  );
}
