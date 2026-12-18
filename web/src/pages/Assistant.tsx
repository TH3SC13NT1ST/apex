import { useMemo, useState } from "react";
import { ArrowRight, BookOpenCheck, CircleAlert, CircleCheck, Send } from "lucide-react";
import { Banner, Card, PageHead } from "../components/ui";
import { QUESTIONS, answer, route } from "../lib/briefing";
import { useNow } from "../lib/hooks";
import type { AllData } from "../lib/types";

/** Rule-based research assistant: fixed questions answered from the exported data by transparent
 *  rules (lib/briefing.ts). No language model is connected, so free text is matched to the closest
 *  supported question by keywords, and anything else is declined instead of guessed. */
export function AssistantPage({ data, q }: { data: AllData; q?: string }) {
  const now = useNow(60000);
  const [text, setText] = useState("");
  const [miss, setMiss] = useState<string | null>(null);
  const active = QUESTIONS.some((x) => x.id === q) ? q! : "portfolio";
  const a = useMemo(() => answer(active, data, now), [active, data, now]);
  const ask = (e: React.FormEvent) => {
    e.preventDefault();
    const id = route(text);
    if (id) {
      setMiss(null);
      window.location.hash = `#/assistant/${id}`;
    } else setMiss(text);
    setText("");
  };
  return (
    <div className="stack">
      <PageHead
        title="Research Assistant"
        lede="Answers built from your own data by fixed, inspectable rules. No AI service is connected, so it only answers the questions below and says when the data can't support a conclusion."
      />
      <form className="search-field" onSubmit={ask} style={{ maxWidth: 720 }}>
        <BookOpenCheck aria-hidden="true" />
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about portfolios, strategies, missing data, evidence…" aria-label="Ask a question" />
        <button className="btn sm primary" disabled={!text.trim()}><Send />Ask</button>
      </form>
      {miss && (
        <Banner tone="info">"{miss}" doesn't match a question these rules can answer. Pick one of the questions below; anything else would be a guess.</Banner>
      )}
      <div className="grid cols-main-side">
        <Card title={a.question} icon={a.sufficient === false ? <CircleAlert style={{ color: "var(--warn)" }} /> : <CircleCheck style={{ color: "var(--pos)" }} />}>
          <div className="answer">
            <p className="answer-summary">{a.summary}</p>
            <ul>{a.points.map((p) => <li key={p}>{p}</li>)}</ul>
            {a.sufficient === false && <Banner tone="warn">Not enough evidence for a firm conclusion. Treat this as a status report, not a finding.</Banner>}
            <div className="row tight">
              <span className="faint">Sources:</span>
              {a.sources.map((s) => <a key={s.href + s.label} href={s.href} className="chip">{s.label} <ArrowRight size={12} /></a>)}
            </div>
          </div>
        </Card>
        <Card title="Questions" flush>
          <div className="q-list">
            {QUESTIONS.map((x) => (
              <a key={x.id} href={`#/assistant/${x.id}`} className={x.id === active ? "on" : ""} aria-current={x.id === active ? "true" : undefined}>{x.question}</a>
            ))}
          </div>
          <div className="card-foot">Every answer is computed from the same files as the rest of the dashboard and recalculated when new data arrives.</div>
        </Card>
      </div>
    </div>
  );
}
