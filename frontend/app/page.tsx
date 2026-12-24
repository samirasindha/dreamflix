"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { useLiveVersion } from "@/components/LiveUpdates";
import { Row } from "@/components/TitleCard";
import { api, type Section } from "@/lib/api";

export default function Home() {
  const { user, loading } = useAuth();
  const version = useLiveVersion();
  const [sections, setSections] = useState<Section[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (loading) return;
    api<{ sections: Section[] }>("/api/home")
      .then((d) => setSections(d.sections))
      .catch((e) => setError(e.message));
  }, [user, loading, version]);

  if (error) return <p className="page error">{error}</p>;
  if (!sections) return <p className="page muted">Loading...</p>;

  // A different pick each day, the same one all day.
  const ready = sections.find((s) => s.id === "ready")?.titles ?? [];
  const day = Math.floor(Date.now() / 86_400_000);
  const featured = ready.length ? ready[day % ready.length] : undefined;

  return (
    <>
      {featured && (
        <section className="hero">
          <video
            className="hero-video"
            src={`/media/clips/${featured.slug}.mp4`}
            poster={featured.poster_url ?? undefined}
            autoPlay
            muted
            loop
            playsInline
          />
          <div className="hero-text">
            <p className="eyebrow">Tonight's pick</p>
            <h1>{featured.name}</h1>
            <p>{featured.logline}</p>
            <Link href={`/title/${featured.slug}`} className="btn">Watch now</Link>
          </div>
        </section>
      )}
      <div className="rows">
        {sections.map((s) => (
          <Row key={s.id} label={s.label} titles={s.titles} />
        ))}
      </div>
    </>
  );
}
