"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/AuthProvider";
import { api } from "@/lib/api";

type Token = { id: string; name: string; prefix: string; created_at: string; last_used_at: string | null };

function when(iso: string | null) {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "never";
}

export default function SettingsPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [tokens, setTokens] = useState<Token[] | null>(null);
  const [name, setName] = useState("Claude Desktop");
  const [fresh, setFresh] = useState<string | null>(null);
  const [paths, setPaths] = useState<{ command: string; script: string } | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  const load = useCallback(() => api<{ tokens: Token[] }>("/api/tokens").then((d) => setTokens(d.tokens)), []);

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login?next=/settings");
      return;
    }
    load();
    api<{ command: string; script: string }>("/api/mcp-config").then(setPaths).catch(() => {});
  }, [user, loading, router, load]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const t = await api<{ token: string }>("/api/tokens", { method: "POST", body: JSON.stringify({ name }) });
      setFresh(t.token);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't make a token.");
    }
  }

  async function revoke(id: string) {
    await api(`/api/tokens/${id}`, { method: "DELETE" });
    load();
  }

  async function copy(text: string, what: string) {
    await navigator.clipboard.writeText(text);
    setCopied(what);
    setTimeout(() => setCopied(""), 1500);
  }

  if (!tokens) return <p className="page muted">Loading...</p>;

  const config = JSON.stringify(
    {
      mcpServers: {
        dreamflix: {
          command: paths?.command ?? "/path/to/dreamflix/.venv/bin/python",
          args: [paths?.script ?? "/path/to/dreamflix/mcp_server/dreamflix_mcp.py"],
          env: { DREAMFLIX_TOKEN: fresh ?? "paste-your-token-here" },
        },
      },
    },
    null,
    2,
  );

  return (
    <div className="page settings">
      <h1 className="page-title">Connect an AI assistant</h1>
      <p className="lead">
        DreamFlix has an MCP server, so an assistant like Claude can search titles and change your list for you.
        Make a token, put it in your assistant&apos;s config, and try asking it to{" "}
        <em>find something cozy and add it to my list</em>. This page updates as it works.
      </p>

      <section className="panel">
        <h2>1. Make a token</h2>
        <form className="token-form" onSubmit={create}>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="Token name" required />
          <button className="btn">Make token</button>
        </form>
        {error && <p className="error">{error}</p>}
        {fresh && (
          <div className="fresh" data-testid="fresh-token">
            <p>Copy it now. You won&apos;t see it again.</p>
            <code>{fresh}</code>
            <button className="btn ghost small" onClick={() => copy(fresh, "token")}>
              {copied === "token" ? "Copied" : "Copy"}
            </button>
          </div>
        )}
        {tokens.length > 0 && (
          <table className="tokens">
            <thead>
              <tr><th>Name</th><th>Starts with</th><th>Made</th><th>Last used</th><th /></tr>
            </thead>
            <tbody>
              {tokens.map((t) => (
                <tr key={t.id}>
                  <td>{t.name}</td>
                  <td><code>{t.prefix}...</code></td>
                  <td>{when(t.created_at)}</td>
                  <td>{when(t.last_used_at)}</td>
                  <td><button className="btn ghost small" onClick={() => revoke(t.id)}>Revoke</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="panel">
        <h2>2. Add DreamFlix to Claude Desktop</h2>
        <p className="muted">
          Settings, Developer, Edit Config, then add this to <code>claude_desktop_config.json</code> and restart
          Claude Desktop. Keep the DreamFlix app running.
        </p>
        <pre className="config">{config}</pre>
        <button className="btn ghost small" onClick={() => copy(config, "config")}>
          {copied === "config" ? "Copied" : "Copy config"}
        </button>
      </section>
    </div>
  );
}
