"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { useLiveVersion } from "@/components/LiveUpdates";
import { Grid } from "@/components/TitleCard";
import { api, type Title } from "@/lib/api";

export default function WatchlistPage() {
  const { user, loading } = useAuth();
  const version = useLiveVersion();
  const router = useRouter();
  const [titles, setTitles] = useState<Title[] | null>(null);

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login?next=/watchlist");
      return;
    }
    api<{ titles: Title[] }>("/api/watchlist").then((d) => setTitles(d.titles));
  }, [user, loading, router, version]);

  if (!titles) return <p className="page muted">Loading...</p>;

  return (
    <div className="page">
      <h1 className="page-title">My list</h1>
      {titles.length === 0 ? (
        <p className="muted">
          Nothing here yet. <Link href="/">Find something to watch</Link>.
        </p>
      ) : (
        <Grid titles={titles} />
      )}
    </div>
  );
}
