import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import DocumentPreviewLoading from "../../components/DocumentPreviewLoading";
import styles from "./index.module.less";

interface MediaDocumentPreviewProps {
  kind: "audio" | "video";
  filename: string;
  /** Streams the original file bytes (same callback the rich previews use). */
  fetchBlob: (onProgress?: (loaded: number, total: number) => void) => Promise<Blob>;
}

/**
 * Audio/video playback for knowledge documents.
 *
 * Media has no extracted text, so the preview would otherwise be empty: fetch
 * the original bytes and hand them to the browser as an object URL. The URL is
 * revoked on unmount/change so a large video does not stay pinned in memory.
 */
export default function MediaDocumentPreview({
  kind,
  filename,
  fetchBlob,
}: MediaDocumentPreviewProps) {
  const { t } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fetchRef = useRef(fetchBlob);
  fetchRef.current = fetchBlob;

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    setUrl(null);
    setError(null);
    void (async () => {
      try {
        const blob = await fetchRef.current();
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      } catch (err) {
        if (cancelled) return;
        setError(
          err instanceof Error && err.message
            ? err.message
            : t("knowledgeBases.previewFailed"),
        );
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // 只随目标文档变化重新拉取；t 变了不需要重下整个视频。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filename, kind]);

  if (error) {
    return <div className={styles.mediaPreviewError}>{error}</div>;
  }
  if (!url) return <DocumentPreviewLoading />;

  return (
    <div className={styles.mediaPreviewBody}>
      {kind === "video" ? (
        <video
          key={url}
          className={styles.mediaPreviewVideo}
          src={url}
          controls
          autoPlay={false}
          preload="metadata"
          playsInline
        />
      ) : (
        <audio key={url} className={styles.mediaPreviewAudio} src={url} controls />
      )}
      <div className={styles.mediaPreviewName} title={filename}>
        {filename}
      </div>
    </div>
  );
}
