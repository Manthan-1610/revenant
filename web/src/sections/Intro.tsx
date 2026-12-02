// Intro header (Req 3.3): the wordmark and the one-line pitch. It renders without the
// Graveyard_Document, so it also heads the page when /api/graveyard fails (Req 3.2).
// Neutral colours only: neither accent has a role here (Req 5.1).
export default function Intro() {
  return (
    <header id="intro" className="pt-4 text-center">
      <h1 className="font-mono text-4xl font-bold tracking-[0.35em] sm:text-5xl">REVENANT</h1>
      <p className="mt-3 text-text/85">
        Resurrects dead APIs from their remains in the Internet Archive.
      </p>
    </header>
  );
}
