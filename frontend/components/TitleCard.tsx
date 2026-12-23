import Link from "next/link";
import type { Title } from "@/lib/api";

/** Two soft colours picked from the slug, so every concept card has its own
 *  look before it has a poster. */
export function dreamColors(slug: string): [string, string] {
  let h = 0;
  for (const ch of slug) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const a = h % 360;
  return [`hsl(${a} 55% 32%)`, `hsl(${(a + 60) % 360} 60% 22%)`];
}

export default function TitleCard({ title }: { title: Title }) {
  const ready = title.status === "ready" && title.poster_url;
  const [c1, c2] = dreamColors(title.slug);
  return (
    <Link href={`/title/${title.slug}`} className={`card ${ready ? "" : "card-dream"}`} data-testid="title-card">
      {ready ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={title.poster_url!} alt="" loading="lazy" />
      ) : (
        <div className="dream-face" style={{ background: `linear-gradient(135deg, ${c1}, ${c2})` }}>
          <span className="dream-badge">not dreamed yet</span>
          <p className="dream-line">{title.logline}</p>
        </div>
      )}
      <div className="card-meta">
        <span className="card-name">{title.name}</span>
        <span className="card-sub">
          {title.duration_seconds}s{title.in_watchlist ? " · on my list" : ""}
        </span>
      </div>
    </Link>
  );
}

export function Row({ label, titles }: { label: string; titles: Title[] }) {
  if (titles.length === 0) return null;
  return (
    <section className="row" aria-label={label}>
      <h2>{label}</h2>
      <div className="row-track">
        {titles.map((t) => (
          <TitleCard key={t.slug} title={t} />
        ))}
      </div>
    </section>
  );
}

export function Grid({ titles }: { titles: Title[] }) {
  return (
    <div className="grid">
      {titles.map((t) => (
        <TitleCard key={t.slug} title={t} />
      ))}
    </div>
  );
}
