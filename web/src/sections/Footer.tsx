// Footer (Req 3.19): the credit line and links to the specs and the repository. Plain anchors
// only, so the page itself makes no third-party request (Req 5.5).
const SPECS_URL = "https://github.com/Manthan-1610/revenant/tree/main/.kiro/specs";
const REPO_URL = "https://github.com/Manthan-1610/revenant";

const LINK = "underline underline-offset-2 hover:text-text";

export default function Footer() {
  return (
    <footer className="border-t border-line pt-7 pb-10 text-sm text-faint">
      <div className="mx-auto flex max-w-[1120px] flex-wrap justify-between gap-x-6 gap-y-3 px-5">
        <span>REVENANT · Built with Kiro for Kiroween 2026</span>
        <span>
          <a className={LINK} href={SPECS_URL}>
            Kiro specs
          </a>
          {" · "}
          <a className={LINK} href={REPO_URL}>
            Source on GitHub
          </a>
        </span>
      </div>
    </footer>
  );
}
