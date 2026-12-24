import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthProvider } from "@/components/AuthProvider";
import Header from "@/components/Header";
import { LiveUpdates } from "@/components/LiveUpdates";
import "./globals.css";

export const metadata: Metadata = {
  title: "DreamFlix",
  description: "Short films, some of which don't exist until you ask for them.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <LiveUpdates>
            <Suspense>
              <Header />
            </Suspense>
            <main>{children}</main>
          </LiveUpdates>
        </AuthProvider>
      </body>
    </html>
  );
}
