import { useEffect, useState } from "react";
import Footer from "./sections/Footer";
import Gaps from "./sections/Gaps";
import HeartMonitor from "./sections/HeartMonitor";
import Hero from "./sections/Hero";
import Proof from "./sections/Proof";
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

  if (load.state === "loading") {
    return <p className="p-6 font-mono text-sm">Exhuming…</p>;
  }
  if (load.state === "error") {
    return (
      <p role="alert" className="p-6 font-mono text-sm">
        Could not load /api/graveyard: {load.message}
      </p>
    );
  }
  const { doc } = load;
  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <Hero doc={doc} />
      <Timeline doc={doc} />
      <HeartMonitor doc={doc} />
      <Gaps doc={doc} />
      <TryIt doc={doc} />
      <Proof doc={doc} />
      <Footer doc={doc} />
    </main>
  );
}
