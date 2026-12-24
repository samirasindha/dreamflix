"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { useLiveVersion } from "@/components/LiveUpdates";
import { Grid } from "@/components/TitleCard";
import { api, type Title } from "@/lib/api";

function Results() {
  const params = useSearchParams();
  const q = params.get("q") ?? "";
  const { user, loading } = useAuth();
  const version = useLiveVersion();
  const [results, setResults] = useState<Title[] | null>(null);

  useEffect(() => {
    if (loading) return;
    let current = true; // ignore answers to older searches that arrive late
    api<{ results: Title[] }>(`/api/titles?q=${encodeURIComponent(q)}`).then((d) => {
      if (current) setResults(d.results);
    });
    return () => {
      current = false;
    };
  }, [q, user, loading, version]);

  return (
    <div className="page">
      <h1 className="page-title">{q ? <>Results for &ldquo;{q}&rdquo;</> : "Everything"}</h1>
      {results === null ? (
        <p className="muted">Searching...</p>
      ) : results.length === 0 ? (
        <p className="muted">Nothing matches yet. Try another word.</p>
      ) : (
        <Grid titles={results} />
      )}
    </div>
  );
}

export default function SearchPage() {
  return (
    <Suspense>
      <Results />
    </Suspense>
  );
}
