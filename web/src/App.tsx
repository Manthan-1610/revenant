import { useEffect, useState } from "react";
import Footer from "./sections/Footer";
import Gaps from "./sections/Gaps";
import HeartMonitor from "./sections/HeartMonitor";
import Hero from "./sections/Hero";
import Intro from "./sections/Intro";
import KiroSection from "./sections/KiroSection";
import Proof from "./sections/Proof";
import StatusBanner from "./sections/StatusBanner";
import Timeline from "./sections/Timeline";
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

// Type and spacing (Req 5.8): body 15 px below 768 px and 16 px from it; section headings are
// `text-2xl` (24 px) or larger; sections are 32 px apart below 768 px and 48 px from it.
const MAIN = "mx-auto max-w-5xl space-y-8 px-4 py-8 text-[15px] md:space-y-12 md:text-base";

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
    // Loading or failed: the intro header plus one message in place of every other section
    // (Req 3.2). The failure message carries the HTTP status or the network error text.
    return (
      <main className={MAIN}>
        <Intro />
        {load.state === "loading" ? (
          <p className="font-mono text-sm">Exhuming…</p>
        ) : (
          <p role="alert" className="font-mono text-sm break-words">
            Could not load /api/graveyard: {load.message}
          </p>
        )}
      </main>
    );
  }
  const { doc } = load;
  return (
    <main className={MAIN}>
      <Intro />
      <Hero doc={doc} />
      <StatusBanner doc={doc} />
      <Timeline doc={doc} />
      <HeartMonitor doc={doc} />
      <Gaps doc={doc} />
      <TryIt doc={doc} />
      <Proof doc={doc} />
      <KiroSection doc={doc} />
      <Footer doc={doc} />
    </main>
  );
}
