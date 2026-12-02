import { useEffect, useState } from "react";
import Footer from "./sections/Footer";
import Hero, { HeroFallback } from "./sections/Hero";
import KiroSection from "./sections/KiroSection";
import Nav from "./sections/Nav";
import Proof from "./sections/Proof";
import Pulse from "./sections/Pulse";
import Ritual from "./sections/Ritual";
import StatsStrip from "./sections/StatsStrip";
import TryIt from "./sections/TryIt";
import type { Graveyard } from "./types";

type Load = { state: "loading" } | { state: "ok"; doc: Graveyard } | { state: "error"; message: string };

// One request per page load (Req 3.1). Module-level, so StrictMode's double effect reuses it.
let request: Promise<Load> | null = null;

function loadGraveyard(): Promise<Load> {
  request ??= fetch("/api/graveyard")
    .then(async (res): Promise<Load> => {
      if (res.status !== 200) return { state: "error", message: `HTTP ${res.status}` };
      return { state: "ok", doc: (await res.json()) as Graveyard };
    })
    .catch((err: unknown): Load => ({
      state: "error",
      message: err instanceof Error ? err.message : String(err),
    }));
  return request;
}

// Section rhythm (Req 5.8): the stats strip has 72 px (48 px below 768 px) above and below, and
// each later section has the same bottom padding and none on top. Body type is set in index.css.
export default function App() {
  const [load, setLoad] = useState<Load>({ state: "loading" });

  useEffect(() => {
    let live = true;
    loadGraveyard().then((result) => {
      if (live) setLoad(result);
    });
    return () => {
      live = false;
    };
  }, []);

  if (load.state !== "ok") {
    // Loading or failed: the nav, the hero kicker and h1, and one message in place of every
    // other section (Req 3.2). The failure message carries the HTTP status or the network error.
    return (
      <>
        <Nav />
        <HeroFallback>
          {load.state === "loading" ? (
            <p className="m-0 font-mono text-sm text-muted">Exhuming…</p>
          ) : (
            <p
              role="alert"
              className="m-0 max-w-[560px] rounded-xl border border-line-2 bg-night-2 px-4 py-3 font-mono text-sm break-words"
            >
              Could not load /api/graveyard: {load.message}
            </p>
          )}
        </HeroFallback>
      </>
    );
  }
  const { doc } = load;
  return (
    <>
      <Nav />
      <Hero doc={doc} />
      <main>
        <StatsStrip doc={doc} />
        <Ritual doc={doc} />
        <Pulse doc={doc} />
        <TryIt doc={doc} />
        <Proof doc={doc} />
        <KiroSection doc={doc} />
      </main>
      <Footer />
    </>
  );
}
