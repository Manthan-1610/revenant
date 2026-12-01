import type { Graveyard } from "../types";

// Footer (Req 3.10): "Built with Kiro" and links to the specs and the repository. Plain
// anchors only, so the page itself makes no third-party request (Req 5.5).
const SPECS_URL = "https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs";
const REPO_URL = "https://github.com/Manthan-1610/revenant";

export default function Footer({ doc }: { doc: Graveyard }) {
  return (
    <footer className="mt-8 border-t border-text/15 py-6 text-sm">
      <p>
        Built with Kiro <span className="font-mono text-text/70">({doc.reanimate.kiro_version})</span>
      </p>
      <ul className="mt-2 space-y-1 break-all">
        <li>
          <a className="underline underline-offset-2 hover:text-text/80" href={SPECS_URL}>
            The Kiro specs: {SPECS_URL}
          </a>
        </li>
        <li>
          <a className="underline underline-offset-2 hover:text-text/80" href={REPO_URL}>
            Source: {REPO_URL}
          </a>
        </li>
      </ul>
    </footer>
  );
}
