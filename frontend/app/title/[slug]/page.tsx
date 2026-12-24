"use client";

import { use, useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { useLiveVersion } from "@/components/LiveUpdates";
import { dreamColors, Row } from "@/components/TitleCard";
import WatchlistButton from "@/components/WatchlistButton";
import { api, ApiError, type TitleDetail } from "@/lib/api";

export default function TitlePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  const { user, loading } = useAuth();
  const version = useLiveVersion();
  const [title, setTitle] = useState<TitleDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (loading) return;
    api<TitleDetail>(`/api/titles/${slug}`)
      .then(setTitle)
      .catch((e) => setError(e instanceof ApiError && e.status === 404 ? "We couldn't find that title." : e.message));
  }, [slug, user, loading, version]);

  if (error) return <p className="page error">{error}</p>;
  if (!title) return <p className="page muted">Loading...</p>;

  const [c1, c2] = dreamColors(title.slug);

  return (
    <div className="page detail">
      {title.video ? (
        <video
          key={title.slug}
          className="player"
          src={title.video.url}
          poster={title.video.poster_url ?? undefined}
          controls
          autoPlay
          playsInline
          data-testid="player"
        />
      ) : (
        <div className="player player-dream" style={{ background: `linear-gradient(135deg, ${c1}, ${c2})` }}>
          <div>
            <span className="dream-badge">not dreamed yet</span>
            <p className="dream-prompt">&ldquo;{title.prompt}&rdquo;</p>
            <button className="btn" disabled title="AI generation arrives in the next build step">
              Dream it (coming soon)
            </button>
          </div>
        </div>
      )}

      <div className="detail-info">
        <h1>{title.name}</h1>
        <p className="detail-sub">
          {title.duration_seconds} seconds · {title.tags.map((t) => t[0].toUpperCase() + t.slice(1)).join(" · ")}
        </p>
        <p className="detail-logline">{title.logline}</p>
        <WatchlistButton key={`${title.slug}-${title.in_watchlist}`} slug={title.slug} initial={title.in_watchlist} />
      </div>

      <Row label="More like this" titles={title.more_like_this} />
    </div>
  );
}
