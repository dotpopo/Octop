import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Button, Tag } from "antd";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router-dom";
import {
  getPublicShare,
  type PublicShareResult,
  type ShareBlock,
  type ShareDocument,
  type ShareProcessEvent,
} from "../Chat/components/share/api";
import styles from "./index.module.less";

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds)) return "";
  return new Date(seconds * 1000).toLocaleString();
}

function roleLabel(role: string, t: ReturnType<typeof useTranslation>["t"]): string {
  if (role === "human") return t("chat.share.roleHuman");
  if (role === "ai") return t("chat.share.roleAi");
  if (role === "tool") return t("chat.share.roleTool");
  return role;
}

function blockText(block: ShareBlock): string {
  for (const key of ["content", "text", "output", "thinking", "arguments"]) {
    const value = block[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  const input = block.input;
  if (typeof input === "string") return input;
  if (input && typeof input === "object") return JSON.stringify(input, null, 2);
  return "";
}

function blockName(block: ShareBlock): string {
  const name = block.name;
  return typeof name === "string" && name.trim() ? name.trim() : "";
}

function MessageBlocks({
  blocks,
  t,
}: {
  blocks: ShareBlock[];
  t: ReturnType<typeof useTranslation>["t"];
}) {
  return (
    <div className={styles.blocks}>
      {blocks.map((block, index) => {
        const key = `${block.type}-${index}`;
        const text = blockText(block);
        const name = blockName(block);
        const type = String(block.type);

        if (type === "text") {
          return (
            <p className={styles.prose} key={key}>
              {text}
            </p>
          );
        }
        if (type === "thinking") {
          return (
            <details className={styles.fold} key={key} open>
              <summary className={styles.foldLabel}>
                {t("chat.share.blockThinking")}
              </summary>
              <pre className={styles.friendly}>{text}</pre>
            </details>
          );
        }
        const label =
          type === "tool_use"
            ? t("chat.share.blockToolUse")
            : type === "tool_result"
              ? t("chat.share.blockToolResult")
              : t("chat.share.blockOther", { type });
        if (type === "tool_use" || type === "tool_result") {
          return (
            <details className={styles.fold} key={key} open>
              <summary className={styles.foldLabel}>
                <span className={styles.toolName}>{name || label}</span>
                <span className={styles.toolKind}>{label}</span>
              </summary>
              {text ? <pre className={styles.friendly}>{text}</pre> : null}
            </details>
          );
        }
        return (
          <details className={styles.fold} key={key} open>
            <summary className={styles.foldLabel}>{label}</summary>
            {text ? <pre className={styles.friendly}>{text}</pre> : null}
            <pre className={styles.raw}>{JSON.stringify(block, null, 2)}</pre>
          </details>
        );
      })}
    </div>
  );
}

function ProcessTimeline({
  events,
  t,
}: {
  events: ShareProcessEvent[];
  t: ReturnType<typeof useTranslation>["t"];
}) {
  if (events.length === 0) return null;
  return (
    <section className={styles.timeline}>
      <h2>{t("chat.share.eventsTitle")}</h2>
      {events.map((event) => (
        <details key={event.event_id} className={styles.event}>
          <summary>
            <span className={styles.eventSeq}>
              {t("chat.share.eventSeq", { seq: event.seq })}
            </span>
            <span className={styles.eventKind}>{event.kind}</span>
            {event.summary ? (
              <span className={styles.eventSummary}>{event.summary}</span>
            ) : null}
            {event.is_error ? (
              <Tag color="red">{t("chat.share.eventError")}</Tag>
            ) : null}
          </summary>
          <pre className={styles.raw}>{JSON.stringify(event, null, 2)}</pre>
        </details>
      ))}
    </section>
  );
}

function DocumentView({
  document,
  t,
}: {
  document: ShareDocument;
  t: ReturnType<typeof useTranslation>["t"];
}) {
  const messages = Array.isArray(document.messages) ? document.messages : [];
  const events = Array.isArray(document.process_events)
    ? document.process_events
    : [];
  const stats = document.stats;
  return (
    <>
      <header className={styles.header}>
        <h1 className={styles.title}>
          {document.thread.title || t("chat.share.pageTitle")}
        </h1>
        <div className={styles.meta}>
          <span>
            {t("chat.share.sharedBy")}: {document.thread.agent_name}
          </span>
          <span>
            {t("chat.share.frozenAt")}: {formatTime(document.created_at)}
          </span>
          <span>
            {t("chat.share.messagesCount")}: {stats.message_count}
          </span>
          <span>
            {t("chat.share.toolUseCount")}: {stats.tool_use_count}
          </span>
          <span>
            {t("chat.share.thinkingCount")}: {stats.thinking_count}
          </span>
          <span>
            {t("chat.share.processEventCount")}: {stats.process_event_count}
          </span>
        </div>
      </header>
      <div className={styles.notice}>{t("chat.share.readOnlyNotice")}</div>
      <section className={styles.messages}>
        {messages.map((message) => {
          const blocks = Array.isArray(message.blocks) ? message.blocks : [];
          // Process-only rows keep their slot in the snapshot so the message
          // count never changes with the include-process toggle; they simply
          // have nothing to render when that toggle was off.
          if (blocks.length === 0) return null;
          return (
            <article className={styles.message} key={message.seq}>
              <div className={styles.messageHead}>
                <Tag>{roleLabel(message.role, t)}</Tag>
                <span>{t("chat.share.seqLabel", { seq: message.seq })}</span>
                <span>{formatTime(message.timestamp)}</span>
              </div>
              <MessageBlocks blocks={blocks} t={t} />
            </article>
          );
        })}
      </section>
      <ProcessTimeline events={events} t={t} />
    </>
  );
}

export default function SharedConversation() {
  const { t } = useTranslation();
  const { token } = useParams<{ token: string }>();
  const navigate = useNavigate();
  const [result, setResult] = useState<PublicShareResult | null>(null);

  const load = useCallback(async () => {
    if (!token) {
      setResult({ status: "not_found" });
      return;
    }
    setResult(null);
    setResult(await getPublicShare(token));
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  let body: ReactNode;
  if (result === null) {
    body = <div className={styles.state}>{t("chat.share.loading")}</div>;
  } else if (result.status === "ok") {
    body = <DocumentView document={result.document} t={t} />;
  } else if (result.status === "not_found") {
    body = <div className={styles.state}>{t("chat.share.notFound")}</div>;
  } else if (result.status === "login_required") {
    body = (
      <div className={styles.state}>
        <div>{t("chat.share.loginRequired")}</div>
        <Button
          type="primary"
          onClick={() =>
            navigate(
              `/login?redirect=${encodeURIComponent(`/share/${token ?? ""}`)}`,
              { replace: true },
            )
          }
        >
          {t("chat.share.loginAction")}
        </Button>
      </div>
    );
  } else if (result.status === "gone") {
    body = <div className={styles.state}>{t("chat.share.gone")}</div>;
  } else {
    body = (
      <div className={styles.state}>
        <div>{t("chat.share.errorTitle")}</div>
        <Button onClick={() => void load()}>{t("chat.share.retry")}</Button>
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <div className={styles.badge}>{t("chat.share.readOnlyTitle")}</div>
      <main className={styles.container}>{body}</main>
    </div>
  );
}
