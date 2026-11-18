import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Input, Select, Spin, Tag } from "antd";
import { CheckCircle2, Search, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { message } from "@/utils/antdMessage";
import {
  expertLibraryApi,
  type LibraryDepartment,
  type LibraryEntry,
} from "../../../api/modules/expertLibrary";
import { useAgent } from "../../../context/AgentContext";
import { pickLocale } from "../../../utils/localizedText";
import { pastelIconBackground } from "../../../utils/pastelIconBackground";
import { apiErrorMessage } from "../../../utils/apiError";
import styles from "../index.module.less";

const PAGE_SIZE = 24;
const TEMPLATE_PREFIX = "library:";

/** Stable pastel per role, so the same role keeps the same chip between visits. */
function tintFor(entryId: string): string {
  let hash = 0;
  for (let i = 0; i < entryId.length; i += 1) {
    hash = (hash * 31 + entryId.charCodeAt(i)) % 9973;
  }
  return pastelIconBackground(null, hash % 8);
}

interface ExpertLibraryTabProps {
  lang: "zh" | "en";
  onCreate: (entry: LibraryEntry) => void;
}

/**
 * The bundled role catalogue as a search surface.
 *
 * These are not installed experts: picking one opens the create drawer with the
 * persona prefilled, so a role the user has never used is one confirm away
 * without 300 packages being written to disk first.
 */
export default function ExpertLibraryTab({ lang, onCreate }: ExpertLibraryTabProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { agents } = useAgent();
  const [query, setQuery] = useState("");
  const [needle, setNeedle] = useState("");
  const [department, setDepartment] = useState("");
  const [departments, setDepartments] = useState<LibraryDepartment[]>([]);
  const [items, setItems] = useState<LibraryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const requestId = useRef(0);
  // Read copy through a ref so ``load`` keeps a stable identity: an effect that
  // re-runs on every render would refetch the page in a loop.
  const tRef = useRef(t);
  tRef.current = t;

  /**
   * Roles already turned into agents, keyed by entry id.
   *
   * A library row is not installed by default, so the list has to say which
   * ones are already sitting in 我的专家 — otherwise the only way to find out is
   * to create a duplicate and trip over the name.
   */
  const created = useMemo(() => {
    const map = new Map<string, string>();
    for (const agent of agents) {
      const template = (agent.template_name || "").trim();
      if (!template.startsWith(TEMPLATE_PREFIX)) continue;
      map.set(template.slice(TEMPLATE_PREFIX.length), agent.agent_id);
    }
    return map;
  }, [agents]);

  useEffect(() => {
    const timer = window.setTimeout(() => setNeedle(query.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    void expertLibraryApi
      .departments()
      .then((data) => setDepartments(data.departments ?? []))
      .catch(() => setDepartments([]));
  }, []);

  const load = useCallback(
    async (offset: number) => {
      const ticket = ++requestId.current;
      if (offset === 0) setLoading(true);
      else setLoadingMore(true);
      try {
        const page = await expertLibraryApi.search({
          q: needle,
          department,
          limit: PAGE_SIZE,
          offset,
        });
        if (ticket !== requestId.current) return;
        setTotal(page.total);
        setItems((prev) => (offset === 0 ? page.items : [...prev, ...page.items]));
      } catch (err: unknown) {
        if (ticket === requestId.current) {
          message.error(
            apiErrorMessage(err, tRef.current("experts.library.loadFailed"), tRef.current),
          );
        }
      } finally {
        if (ticket === requestId.current) {
          setLoading(false);
          setLoadingMore(false);
        }
      }
    },
    [department, needle],
  );

  useEffect(() => {
    void load(0);
  }, [load]);

  const departmentOptions = useMemo(
    () => [
      { value: "", label: t("experts.library.allDepartments") },
      ...departments.map((item) => ({
        value: item.key,
        label: `${pickLocale(item.label, lang)} · ${item.total}`,
      })),
    ],
    [departments, lang, t],
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div className={styles.gridToolbar}>
        <div className={styles.gridToolbarLeft}>
          <span className={styles.gridCount}>
            {t("experts.library.total", { total })}
          </span>
          <Select
            size="small"
            value={department}
            onChange={setDepartment}
            options={departmentOptions}
            style={{ minWidth: 150 }}
          />
        </div>
        <div className={styles.gridToolbarRight}>
          <Input
            className={styles.toolbarSearch}
            prefix={<Search size={14} />}
            allowClear
            value={query}
            placeholder={t("experts.library.searchPlaceholder")}
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
      </div>

      {loading ? (
        <div style={{ padding: 40, textAlign: "center" }}>
          <Spin />
        </div>
      ) : items.length === 0 ? (
        <div className={styles.searchEmpty}>{t("experts.library.empty")}</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {items.map((entry) => (
            <div
              key={entry.entry_id}
              data-library-entry={entry.entry_id}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 10,
                padding: "8px 12px",
                border: "1px solid var(--fn-border-secondary)",
                borderRadius: 10,
                background: "var(--fn-bg-primary)",
              }}
            >
              {/* The upstream emoji renders as tofu in some fonts, so the
                  chip falls back to the role's first character. */}
              <span
                aria-hidden
                style={{
                  width: 28,
                  height: 28,
                  flex: "0 0 28px",
                  borderRadius: 8,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  background: tintFor(entry.entry_id),
                  color: "#334155",
                  fontSize: 13,
                  fontWeight: 600,
                }}
              >
                {pickLocale(entry.label, lang).slice(0, 1)}
              </span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span style={{ fontWeight: 600, fontSize: 13 }}>
                    {pickLocale(entry.label, lang)}
                  </span>
                  <Tag bordered={false} style={{ marginInlineEnd: 0 }}>
                    {pickLocale(entry.department, lang)}
                  </Tag>
                </div>
                <div
                  style={{
                    color: "var(--fn-text-tertiary)",
                    fontSize: 12,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {pickLocale(entry.summary, lang)}
                </div>
              </div>
              <Button
                size="small"
                icon={created.has(entry.entry_id) ? <CheckCircle2 size={12} /> : <Sparkles size={12} />}
                onClick={() =>
                  created.has(entry.entry_id)
                    ? navigate(`/chat/${created.get(entry.entry_id)}`)
                    : onCreate(entry)
                }
              >
                {created.has(entry.entry_id)
                  ? t("experts.library.openCreated")
                  : t("experts.library.create")}
              </Button>
            </div>
          ))}
          {items.length < total ? (
            <Button
              type="dashed"
              loading={loadingMore}
              onClick={() => void load(items.length)}
              style={{ alignSelf: "center" }}
            >
              {t("experts.library.loadMore", { count: total - items.length })}
            </Button>
          ) : null}
        </div>
      )}
    </div>
  );
}
