import type { Label } from "@/lib/api";
import { type Language, translate } from "@/lib/messages";

// Each label has its own shape as well as colour, for people who cannot tell colours apart.
const SHAPES: Record<Label, React.ReactNode> = {
  urgent: <path d="M10 2 19 18H1Z" />,
  soon: <path d="M10 1 19 10 10 19 1 10Z" />,
  watch: <circle cx="10" cy="10" r="7" fill="none" stroke="currentColor" strokeWidth="4" />,
  fine: <circle cx="10" cy="10" r="9" />,
  not_sure: <path d="M2 8h16v4H2Z" />,
};

export function UrgencyBadge(props: { label: Label | null; language: Language; large?: boolean }) {
  const { label, language } = props;
  if (!label) return <span className="badge badge-none">{translate(language, "label.none")}</span>;
  return (
    <span className={`badge badge-${label} ${props.large ? "badge-large" : ""}`}>
      <svg viewBox="0 0 20 20" aria-hidden="true" fill="currentColor">
        {SHAPES[label]}
      </svg>
      {translate(language, `label.${label}`)}
    </span>
  );
}
