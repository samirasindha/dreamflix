"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { useAuth } from "./AuthProvider";

type WatchlistEvent = {
  type: "watchlist";
  action: "added" | "removed";
  slug: string;
  name: string;
  source: "assistant" | "web";
};

/** `version` goes up whenever this user's list changes anywhere (another
 *  tab, or an AI assistant through the MCP server). Pages put it in their
 *  effect dependencies to refetch. */
const LiveContext = createContext<{ version: number }>({ version: 0 });

export function LiveUpdates({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [version, setVersion] = useState(0);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    // EventSource reconnects by itself if the connection drops.
    const source = new EventSource("/api/events");
    source.addEventListener("watchlist", (e) => {
      const ev: WatchlistEvent = JSON.parse((e as MessageEvent).data);
      setVersion((v) => v + 1);
      if (ev.source === "assistant") {
        setToast(
          ev.action === "added"
            ? `Your assistant added "${ev.name}" to your list`
            : `Your assistant removed "${ev.name}" from your list`,
        );
      }
    });
    return () => source.close();
  }, [user]);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(id);
  }, [toast]);

  return (
    <LiveContext.Provider value={{ version }}>
      {children}
      {toast && (
        <div className="toast" role="status" data-testid="toast">
          <span className="toast-dot" aria-hidden />
          {toast}
        </div>
      )}
    </LiveContext.Provider>
  );
}

export function useLiveVersion() {
  return useContext(LiveContext).version;
}
