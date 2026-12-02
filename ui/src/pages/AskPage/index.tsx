import type { SectionHeader } from "../../components/App/SectionTabs";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { IconMessageQuestion, IconTrash } from "@tabler/icons-react";
import { EmptyState, PageContainer, PageHeader } from "../../components/ui";
import { PermittedButton } from "../../components/ui/PermittedButton";
import { usePermission } from "../../hooks/usePermission";
import { AnswerCard } from "../../components/Analyst/AnswerCard";
import {
  useAsk,
  useConversation,
  useConversations,
  useCreateConversation,
  useDeleteConversation,
  useVocabulary,
} from "../../api/analystApi";
import { problemsOf } from "../../api/understandApi";
import { analystText as t } from "../../i18n/analyst.en";
import { routes } from "../../utils/routes";
import { ago } from "../../components/Understand/bits";
import "../../components/Analyst/analyst.css";

/**
 * ASK (ADR 0002, 0006): questions in plain language, answered from the approved
 * semantic model. The open conversation is in the address (`?c=<id>`), so Back works.
 */
export function AskPage({ header }: { header?: SectionHeader } = {}) {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [params, setParams] = useSearchParams();
  const selected = params.get("c");
  const open = (id: string | null) => setParams(id ? { c: id } : {});

  // The environment UNDERSTAND profiles and defines in: the vocabulary lives there.
  const env = "dev";
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const { data: conversations = [] } = useConversations(projectId);
  const { data: conversation } = useConversation(projectId, selected);
  const { data: vocabulary } = useVocabulary(projectId, env);
  const create = useCreateConversation(projectId);
  const remove = useDeleteConversation(projectId);
  const ask = useAsk(projectId);
  const mayAsk = usePermission("analyst.ask");
  const messages = conversation?.messages ?? [];
  // Nothing approved: there is nothing to answer with, so the page leads to
  // where metrics are defined instead of offering a question box that cannot work.
  const noMetrics = !!vocabulary && vocabulary.metrics.length === 0;

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || ask.isPending || !mayAsk) return; // Enter obeys the same rule as the button
    setPending(q);
    setQuestion("");
    try {
      const id = selected ?? (await create.mutateAsync(undefined)).id;
      if (!selected) open(id);
      await ask.mutateAsync({ conversationId: id, question: q, env });
    } catch {
      setQuestion(q); // keep what was typed; the error is shown below
    } finally {
      setPending(null);
    }
  };

  return (
    <PageContainer>
      <PageHeader
        title={header?.title ?? t.title}
        description={header ? header.description : t.description}
        tabs={header?.tabs}
      />
      {noMetrics && conversations.length === 0 ? (
        <EmptyState
          icon={IconMessageQuestion}
          title={t.noMetricsTitle}
          description={t.noMetricsBody}
          action={
            <Link className="tui-btn tui-btn--primary tui-btn--md" to={routes.data(projectId, "metrics")}>
              <span className="tui-btn__content"><span className="tui-btn__label">{t.defineMetrics}</span></span>
            </Link>
          }
        />
      ) : (
      <div className="ask-layout">
        <aside className="ask-side" aria-label="Conversations">
          <PermittedButton permission="analyst.ask" variant="secondary" onClick={() => open(null)}>{t.newConversation}</PermittedButton>
          <span className="ask-label">{t.yourConversations}</span>
          {conversations.length === 0 && <p className="ask-dim">{t.noConversations}</p>}
          {conversations.map((c) => (
            <div key={c.id} className="ask-conv">
              <button type="button" className={`ask-conv__open${c.id === selected ? " is-active" : ""}`}
                aria-current={c.id === selected ? "true" : undefined} onClick={() => open(c.id)}>
                <span className="ask-conv__title">{c.title || t.newConversation}</span>
                <span className="ask-conv__sub">{ago(c.updated_at)}</span>
              </button>
              <button type="button" className="ask-conv__delete" aria-label={`${t.deleteConversation}: ${c.title}`}
                onClick={() => remove.mutate(c.id, { onSuccess: () => c.id === selected && open(null) })}>
                <IconTrash size={16} aria-hidden="true" />
              </button>
            </div>
          ))}
          <p className="ask-dim">{t.onlyYou}</p>
        </aside>

        <section className="ask-main" aria-label="Conversation">
          <div className="ask-thread" aria-live="polite">
            {messages.length === 0 && !pending && (
              <p className="ask-dim">{vocabulary && vocabulary.metrics.length === 0 ? t.nothingApproved : t.empty}</p>
            )}
            {messages.map((m) => (
              <div key={m.id} className="ask-thread">
                <div className="ask-question">{m.question}</div>
                <AnswerCard answer={m.answer} projectId={projectId} onChoose={(option) => send(`${m.question} — ${option}`)} />
              </div>
            ))}
            {pending && (
              <div className="ask-thread">
                <div className="ask-question">{pending}</div>
                <p role="status" className="ask-dim">{t.asking}</p>
              </div>
            )}
          </div>
          {(ask.isError || create.isError) && <p role="alert" className="ask-error">{problemsOf(ask.error ?? create.error).join("; ")}</p>}
          <form className="ask-form" onSubmit={(e) => { e.preventDefault(); void send(question); }}>
            <label htmlFor="ask-question" className="ask-label">{t.yourQuestion}</label>
            <div className="ask-form__row">
              <textarea id="ask-question" rows={2} value={question} placeholder={t.placeholder} disabled={noMetrics}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(question); }
                }} />
              <PermittedButton permission="analyst.ask" variant="primary" type="submit" disabled={noMetrics || !question.trim() || ask.isPending}>
                {t.ask}
              </PermittedButton>
            </div>
            <span className="ask-dim">{t.privacy}</span>
          </form>
        </section>

        <aside className="ask-knows" aria-label={t.knows}>
          <h2>{t.knows}</h2>
          <p className="ask-dim">
            {t.knowsHint} <Link to={routes.data(projectId, "metrics")}>{t.understandModel}</Link>.
          </p>
          <span className="ask-label">{t.metrics}</span>
          <ul>
            {(vocabulary?.metrics ?? []).map((m) => (
              <li key={m.name}>
                <strong>{m.name}</strong>
                <small>{[m.formula, m.unit, m.dated ? t.dated : null].filter(Boolean).join(" · ")}</small>
              </li>
            ))}
          </ul>
          {!!vocabulary?.dimensions.length && (
            <>
              <span className="ask-label">{t.dimensions}</span>
              <div className="ask-pills">{vocabulary.dimensions.map((d) => <span key={d.name}>{d.name}</span>)}</div>
            </>
          )}
          {Object.entries(vocabulary?.ambiguous ?? {}).map(([term, names]) => (
            <p key={term} className="ask-note">{t.ambiguous(term, names.join(", "))}</p>
          ))}
        </aside>
      </div>
      )}
    </PageContainer>
  );
}
