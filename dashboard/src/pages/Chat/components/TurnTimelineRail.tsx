import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
  type RefObject,
} from "react";
import { Popover, Tooltip } from "antd";
import { ChevronsUp } from "lucide-react";
import type { VirtuosoHandle } from "react-virtuoso";
import { useTranslation } from "react-i18next";
import cx from "classnames";
import type { ChatMessage } from "../hooks/useChat";
import type { MessageGroup } from "../utils/messageGrouping";
import {
  TURN_TIMELINE_HOVER_CLOSE_DELAY_S,
  TURN_TIMELINE_HOVER_OPEN_DELAY_S,
  TURN_TIMELINE_MIN_TURNS,
  TURN_TIMELINE_MIN_WIDTH_PX,
  TURN_TIMELINE_ROW_PX,
  TURN_TIMELINE_VIRTUALIZE_THRESHOLD,
  alignElementToScrollerTop,
  buildTurnTimelineItems,
  mergeTurnPositions,
  prefersReducedMotion,
  readElementDirection,
  resolveActiveTurnId,
  resolveFlashTarget,
  resolveFollowPinnedTurnId,
  tickVisualForDistance,
  visibleTurnWindow,
  type TurnTimelineItem,
} from "../utils/turnTimeline";
import styles from "./TurnTimelineRail.module.less";

const FLASH_CLASS = "turn-timeline-flash";
const FLASH_MS = 700;
const JUMP_RETRY_FRAMES = 90;
/** Keep the target anchored while Virtuoso re-measures item heights. */
const TURN_TIMELINE_SETTLE_FRAMES = 45;

interface TurnTimelineRailProps {
  messages: ChatMessage[];
  messageGroups: MessageGroup[];
  isStreaming?: boolean;
  /** When true (pinned near bottom), keep the latest tick active. */
  following?: boolean;
  useVirtual: boolean;
  firstItemIndex: number;
  scrollerRef: RefObject<HTMLElement | null>;
  containerRef: RefObject<HTMLDivElement | null>;
  virtuosoRef: RefObject<VirtuosoHandle | null>;
  bubbleRefsMap: MutableRefObject<Map<string, HTMLDivElement>>;
  wrapperRef: RefObject<HTMLDivElement | null>;
  armProgrammaticGuard: (ms?: number) => void;
  onVisibilityChange?: (visible: boolean) => void;
  /** Leave follow mode so a jump is not undone by the next history prepend. */
  suspendFollow?: () => void;
  /** Older pages still exist: offer a one-click jump to the first turn. */
  historyHasMore?: boolean;
  historyLoadingToStart?: boolean;
  onJumpToStart?: () => void;
}

function flashElement(anchor: HTMLElement): void {
  const el = resolveFlashTarget(anchor);
  el.classList.remove(FLASH_CLASS);
  void el.offsetWidth;
  el.classList.add(FLASH_CLASS);
  window.setTimeout(() => {
    el.classList.remove(FLASH_CLASS);
  }, FLASH_MS);
}

export default function TurnTimelineRail({
  messages,
  messageGroups,
  isStreaming,
  following = false,
  useVirtual,
  firstItemIndex,
  scrollerRef,
  containerRef,
  virtuosoRef,
  bubbleRefsMap,
  wrapperRef,
  armProgrammaticGuard,
  onVisibilityChange,
  suspendFollow,
  historyHasMore,
  historyLoadingToStart,
  onJumpToStart,
}: TurnTimelineRailProps) {
  const { t } = useTranslation();
  const railScrollRef = useRef<HTMLDivElement | null>(null);
  const [hoverIndex, setHoverIndex] = useState<number | undefined>(undefined);
  const [activeMessageId, setActiveMessageId] = useState<string | undefined>(
    undefined,
  );
  const [wideEnough, setWideEnough] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [textDirection, setTextDirection] = useState<"ltr" | "rtl">("ltr");
  const [railViewport, setRailViewport] = useState({
    scrollTop: 0,
    height: 0,
  });

  const turns = useMemo(
    () =>
      buildTurnTimelineItems(
        messages,
        messageGroups,
        {
          userFallback: t("chat.turnTimeline.userFallback"),
          emptyAssistant: t("chat.turnTimeline.emptyAssistant"),
          runningAssistant: t("chat.turnTimeline.runningAssistant"),
        },
        { isStreaming },
      ),
    [messages, messageGroups, isStreaming, t],
  );

  // A freshly opened long thread may hold only one loaded turn (long tool
  // runs eat the 25-message page). Keep the rail mounted for the "load all /
  // jump to first turn" action instead of hiding it entirely.
  const hasStartAction = Boolean(historyHasMore && onJumpToStart);
  const showRail =
    wideEnough && (turns.length >= TURN_TIMELINE_MIN_TURNS || hasStartAction);

  useEffect(() => {
    onVisibilityChange?.(showRail);
  }, [showRail, onVisibilityChange]);

  useEffect(() => {
    setReducedMotion(prefersReducedMotion());
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setReducedMotion(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    const update = () => {
      setWideEnough(el.clientWidth >= TURN_TIMELINE_MIN_WIDTH_PX);
      setTextDirection(readElementDirection(el));
    };
    update();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }
    const ro = new ResizeObserver(update);
    ro.observe(el);
    const mo = new MutationObserver(update);
    mo.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["dir"],
    });
    return () => {
      ro.disconnect();
      mo.disconnect();
    };
  }, [wrapperRef]);

  useEffect(() => {
    const el = railScrollRef.current;
    if (!el || !showRail) return;
    const sync = () => {
      setRailViewport({
        scrollTop: el.scrollTop,
        height: el.clientHeight,
      });
    };
    sync();
    el.addEventListener("scroll", sync, { passive: true });
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", sync);
      return () => {
        el.removeEventListener("scroll", sync);
        window.removeEventListener("resize", sync);
      };
    }
    const ro = new ResizeObserver(sync);
    ro.observe(el);
    return () => {
      el.removeEventListener("scroll", sync);
      ro.disconnect();
    };
  }, [showRail, turns.length]);

  const getScroller = useCallback((): HTMLElement | null => {
    if (useVirtual) return scrollerRef.current;
    return containerRef.current;
  }, [useVirtual, scrollerRef, containerRef]);

  const measureActive = useCallback(() => {
    const pinned = resolveFollowPinnedTurnId(turns, { following });
    if (pinned) {
      setActiveMessageId(pinned);
      return;
    }

    const scroller = getScroller();
    if (!scroller || turns.length === 0) {
      setActiveMessageId(undefined);
      return;
    }
    const scrollerRect = scroller.getBoundingClientRect();
    const measured: Array<{ messageId: string; start: number; end: number }> =
      [];
    for (const turn of turns) {
      const el =
        bubbleRefsMap.current.get(turn.messageId) ??
        (scroller.querySelector(
          `[data-message-id="${CSS.escape(turn.messageId)}"]`,
        ) as HTMLElement | null);
      if (!el) continue;
      const rect = el.getBoundingClientRect();
      const start = scroller.scrollTop + rect.top - scrollerRect.top;
      measured.push({
        messageId: turn.messageId,
        start,
        end: start + rect.height,
      });
    }
    // Turns outside the mounted window are interpolated by group count. A
    // fixed 140px per group is far off for tool-heavy threads (measured groups
    // here average ~520px), which made the active tick lag several turns
    // behind. Derive the unit from the list's own measured height instead.
    const estimatedUnitHeight =
      scroller.scrollHeight / Math.max(1, messageGroups.length);
    const positions = mergeTurnPositions({
      turns,
      measured,
      estimatedUnitHeight,
    });
    setActiveMessageId(
      resolveActiveTurnId({
        positions,
        scrollOffsetPx: scroller.scrollTop,
        viewportHeightPx: scroller.clientHeight,
      }),
    );
  }, [bubbleRefsMap, following, getScroller, messageGroups.length, turns]);

  useEffect(() => {
    const scroller = getScroller();
    if (!scroller) return;
    const onScroll = () => {
      measureActive();
    };
    measureActive();
    scroller.addEventListener("scroll", onScroll, { passive: true });
    return () => scroller.removeEventListener("scroll", onScroll);
  }, [getScroller, measureActive, messages.length, useVirtual]);

  const activeIndex = useMemo(() => {
    if (!activeMessageId) return -1;
    return turns.findIndex((turn) => turn.messageId === activeMessageId);
  }, [activeMessageId, turns]);

  useEffect(() => {
    if (!showRail || activeIndex < 0 || turns.length < 2) return;
    const scroller = railScrollRef.current;
    if (!scroller) return;
    const rowTop = activeIndex * TURN_TIMELINE_ROW_PX;
    const rowBottom = rowTop + TURN_TIMELINE_ROW_PX;
    if (rowTop < scroller.scrollTop) {
      scroller.scrollTop = rowTop;
    } else if (rowBottom > scroller.scrollTop + scroller.clientHeight) {
      scroller.scrollTop = rowBottom - scroller.clientHeight;
    }
  }, [activeIndex, showRail, turns.length]);

  const jumpToTurn = useCallback(
    (turn: TurnTimelineItem) => {
      const scroller = getScroller();
      if (!scroller) return;
      // Opening an older turn is an explicit intent: stay out of follow mode
      // until the user returns to the bottom, otherwise the next history
      // prepend or streaming dep re-pins the view to the newest turn.
      suspendFollow?.();
      // Instant jumps settle in one frame, so the guard only needs to cover
      // the scroll event itself — a long guard would swallow the user's next
      // wheel gesture.
      armProgrammaticGuard(120);
      // Instant alignment: a smooth animation competes with prepend/follow
      // scrolls and some WebViews never advance it at all, which made ticks
      // look dead. The flash below still gives the user a visual cue.
      const behavior: ScrollBehavior = "auto";

      let flashed = false;
      const tryAlign = (syncActive: boolean): boolean => {
        const target =
          bubbleRefsMap.current.get(turn.messageId) ??
          (scroller.querySelector(
            `[data-message-id="${CSS.escape(turn.messageId)}"]`,
          ) as HTMLElement | null);
        if (!target) return false;
        alignElementToScrollerTop(scroller, target, behavior);
        if (!flashed) {
          flashElement(target);
          flashed = true;
        }
        if (syncActive) measureActive();
        return true;
      };

      const mountedAtStart = tryAlign(true);

      // Virtuoso only mounts a small window. Let it position and render the
      // target group with its own index/size cache. Setting scrollTop by hand
      // fights that cache while item heights are still being measured and can
      // collapse the measured content height by more than 20%.
      if (!mountedAtStart && useVirtual) {
        // scrollToIndex expects a 0-based index into `data`, NOT the absolute
        // index offset by firstItemIndex. Passing the absolute index is out
        // of range and silently clamps to the newest item, which looked like
        // the jump did nothing at all.
        virtuosoRef.current?.scrollToIndex({
          index: turn.groupIndex,
          align: "start",
          behavior: "auto",
        });
      }
      // Keep aligning across the settling window: the target appears as soon
      // as Virtuoso renders it, and re-measuring heights can push it away
      // again for a few hundred milliseconds.
      let attempts = JUMP_RETRY_FRAMES;
      let settleFrames = 0;
      const retry = () => {
        if (!scroller.isConnected) return;
        if (tryAlign(settleFrames === 0)) {
          settleFrames += 1;
          if (settleFrames < TURN_TIMELINE_SETTLE_FRAMES) {
            window.requestAnimationFrame(retry);
          }
          return;
        }
        settleFrames = 0;
        if (--attempts <= 0) return;
        window.requestAnimationFrame(retry);
      };
      window.requestAnimationFrame(retry);
    },
    [
      armProgrammaticGuard,
      bubbleRefsMap,
      firstItemIndex,
      getScroller,
      measureActive,
      suspendFollow,
      useVirtual,
      virtuosoRef,
    ],
  );

  if (turns.length < TURN_TIMELINE_MIN_TURNS && !hasStartAction) {
    return null;
  }

  const totalHeight = turns.length * TURN_TIMELINE_ROW_PX;
  const forceFull = turns.length < TURN_TIMELINE_VIRTUALIZE_THRESHOLD;
  const tickWindow = visibleTurnWindow({
    count: turns.length,
    scrollTop: railViewport.scrollTop,
    viewportHeight: railViewport.height || totalHeight,
    forceFull,
  });
  const previewPlacement = textDirection === "rtl" ? "leftTop" : "rightTop";

  return (
    <nav
      className={cx(styles.rail, showRail && styles.railVisible)}
      aria-label={t("chat.turnTimeline.label")}
      aria-hidden={!showRail}
      data-testid="turn-timeline-rail"
      data-item-count={turns.length}
      data-visible={showRail ? "true" : "false"}
      data-direction={textDirection}
    >
      {historyHasMore && onJumpToStart ? (
        <Tooltip
          title={t("chat.turnTimeline.jumpToStart")}
          placement="right"
          mouseEnterDelay={TURN_TIMELINE_HOVER_OPEN_DELAY_S}
        >
          <button
            type="button"
            className={styles.startButton}
            aria-label={t("chat.turnTimeline.jumpToStart")}
            data-testid="turn-timeline-jump-start"
            disabled={Boolean(historyLoadingToStart)}
            onClick={onJumpToStart}
          >
            <ChevronsUp size={14} aria-hidden />
          </button>
        </Tooltip>
      ) : null}
      <div
        ref={railScrollRef}
        className={styles.railScroll}
        onPointerLeave={() => setHoverIndex(undefined)}
      >
        <div className={styles.railInner} style={{ height: totalHeight }}>
          {turns.slice(tickWindow.start, tickWindow.end).map((turn, offset) => {
            const index = tickWindow.start + offset;
            const isActive = index === activeIndex;
            const visual = tickVisualForDistance(index, hoverIndex);
            const scrollActiveNoHover = hoverIndex === undefined && isActive;
            const opacity = scrollActiveNoHover
              ? 0.9
              : turn.isRunning
              ? Math.max(visual.opacity, 0.72)
              : visual.opacity;
            const scaleX =
              reducedMotion && hoverIndex !== undefined
                ? hoverIndex === index
                  ? 2.6
                  : 1
                : visual.scaleX;
            const barClass = cx(
              styles.tickBar,
              visual.colorTone === "focus"
                ? styles.tickBarFocus
                : styles.tickBarMuted,
              scrollActiveNoHover && styles.tickBarActive,
            );

            return (
              <div
                key={turn.messageId}
                className={styles.tickRow}
                style={{
                  transform: `translateY(${index * TURN_TIMELINE_ROW_PX}px)`,
                }}
              >
                <Popover
                  trigger="hover"
                  placement={previewPlacement}
                  arrow={false}
                  mouseEnterDelay={TURN_TIMELINE_HOVER_OPEN_DELAY_S}
                  mouseLeaveDelay={TURN_TIMELINE_HOVER_CLOSE_DELAY_S}
                  overlayClassName={styles.previewOverlay}
                  content={
                    /* One searchable list of the user's own questions, not a
                       single-turn preview: hovering any tick opens the same
                       index so any turn can be reached without scrubbing. */
                    <div className={styles.previewList}>
                      <div className={styles.previewListHead}>
                        {t("chat.turnTimeline.quickJump")}
                      </div>
                      <div className={styles.previewListScroll}>
                        {turns.map((item, itemIndex) => (
                          <button
                            key={item.messageId}
                            type="button"
                            className={cx(
                              styles.previewRow,
                              itemIndex === hoverIndex &&
                                styles.previewRowActive,
                            )}
                            onClick={() => jumpToTurn(item)}
                          >
                            <span className={styles.previewRowIndex}>
                              {itemIndex + 1}
                            </span>
                            <span className={styles.previewRowText}>
                              {item.userPreview}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  }
                >
                  <button
                    type="button"
                    className={styles.tickButton}
                    aria-current={isActive ? "location" : undefined}
                    aria-label={t("chat.turnTimeline.jumpToQuery", {
                      index: String(index + 1),
                    })}
                    aria-posinset={index + 1}
                    aria-setsize={turns.length}
                    data-testid={`turn-timeline-tick-${index}`}
                    data-message-id={turn.messageId}
                    data-active={isActive ? "true" : "false"}
                    data-running={turn.isRunning ? "true" : "false"}
                    data-visual-tone={visual.tone}
                    onBlur={() => setHoverIndex(undefined)}
                    onFocus={() => setHoverIndex(index)}
                    onPointerEnter={() => setHoverIndex(index)}
                    onPointerLeave={() => setHoverIndex(undefined)}
                    onClick={() => {
                      // Tick 0 is only the oldest *loaded* turn while older
                      // pages exist — make it reach the real first turn.
                      if (index === 0 && historyHasMore && onJumpToStart) {
                        onJumpToStart();
                        return;
                      }
                      jumpToTurn(turn);
                    }}
                  >
                    <span
                      className={barClass}
                      style={{
                        opacity,
                        transform: `scaleX(${scaleX})`,
                      }}
                    />
                  </button>
                </Popover>
              </div>
            );
          })}
        </div>
      </div>
    </nav>
  );
}
