import type { Graveyard } from "../types";

// Placeholder; task 4.2 fills in the footer links (Req 3.10).
export default function Footer({ doc }: { doc: Graveyard }) {
  return (
    <footer className="py-6 text-sm">
      <p>Built with Kiro ({doc.reanimate.kiro_version})</p>
    </footer>
  );
}
