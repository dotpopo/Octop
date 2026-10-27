/**
 * Pure helpers for knowledge-document preview / download affordances.
 * Shared by Knowledge Bases and Chat citation preview (no page imports).
 */

export function isEditableKnowledgeDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
}): boolean {
  if (doc.is_dir) return false;
  const ct = (doc.content_type || "").toLowerCase();
  if (ct === "text/plain" || ct === "text/markdown") {
    return true;
  }
  const name = (doc.filename || "").toLowerCase();
  return name.endsWith(".md") || name.endsWith(".txt");
}

/**
 * Show download when the on-disk file is still available (upload or
 * in-app note). Missing originals (deleted from disk) stay hidden.
 */
export function canDownloadKnowledgeOriginal(doc: {
  is_dir?: boolean;
  has_original?: boolean;
  content_type?: string;
  filename?: string;
}): boolean {
  if (doc.is_dir) return false;
  if (doc.has_original === false) return false;
  return true;
}

/** Markdown files get rendered preview (not a raw ``<pre>`` dump). */
export function isKnowledgeMarkdownDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
}): boolean {
  if (doc.is_dir) return false;
  const ct = (doc.content_type || "").toLowerCase();
  if (ct === "text/markdown") return true;
  const name = (doc.filename || "").toLowerCase();
  return name.endsWith(".md") || name.endsWith(".markdown");
}

/** Editor format for a knowledge document: markdown or plain text. */
export function textFormatForDocument(doc: {
  content_type?: string;
  filename?: string;
}): "md" | "txt" {
  const ct = (doc.content_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  if (ct === "text/plain" || name.endsWith(".txt")) return "txt";
  return "md";
}

/** HTML files render in a sandboxed iframe instead of a ``<pre>`` dump. */
export function isKnowledgeHtmlDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
}): boolean {
  if (doc.is_dir) return false;
  const ct = (doc.content_type || "").toLowerCase();
  if (ct === "text/html") return true;
  const name = (doc.filename || "").toLowerCase();
  return name.endsWith(".html") || name.endsWith(".htm");
}

const AUDIO_EXTS = new Set([
  "mp3",
  "wav",
  "m4a",
  "aac",
  "flac",
  "ogg",
  "opus",
]);
const VIDEO_EXTS = new Set(["mp4", "m4v", "mov", "webm", "mkv", "avi"]);

/**
 * Audio/video kind for a document, or ``null`` when it is not media.
 *
 * Media is stored and played back, never text-extracted: the backend skips
 * indexing for ``audio/*`` and ``video/*`` instead of failing the document.
 */
export function mediaKindForDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
}): "audio" | "video" | null {
  if (doc.is_dir) return null;
  const ct = (doc.content_type || "").toLowerCase();
  if (ct.startsWith("video/")) return "video";
  if (ct.startsWith("audio/")) return "audio";
  const ext = knowledgeDocumentExt(doc.filename);
  if (VIDEO_EXTS.has(ext)) return "video";
  if (AUDIO_EXTS.has(ext)) return "audio";
  return null;
}

export function isKnowledgeMediaDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
}): boolean {
  return mediaKindForDocument(doc) !== null;
}

function knowledgeDocumentExt(filename: string | undefined): string {
  const name = (filename || "").toLowerCase();
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot + 1) : "";
}

/** Original-file rich viewers (DocumentPreviewCore). */
const RICH_PREVIEW_EXTS = new Set([
  "pdf",
  "docx",
  "pptx",
  "xls",
  "xlsx",
  "xlsm",
]);

/** UTF-8 / extracted-text preview (Markdown or ``<pre>``). */
const TEXT_PREVIEW_EXTS = new Set([
  "md",
  "markdown",
  "txt",
  "rst",
  "html",
  "htm",
  "json",
  "jsonl",
  "yaml",
  "yml",
  "csv",
  "tsv",
  // Legacy PowerPoint: no in-browser slide renderer — use extracted text.
  "ppt",
  // Legacy Word (OLE compound document): docx-preview only parses OOXML.
  "doc",
]);

/** Whether the Eye action should be enabled for this knowledge document. */
export function canPreviewKnowledgeDocument(doc: {
  is_dir?: boolean;
  content_type?: string;
  filename?: string;
  has_original?: boolean;
}): boolean {
  if (doc.is_dir) return false;
  if (isKnowledgeMarkdownDocument(doc) || isEditableKnowledgeDocument(doc)) {
    return true;
  }
  // Audio/video: playable in the preview dialog (no text extraction).
  if (isKnowledgeMediaDocument(doc)) return true;
  const ext = knowledgeDocumentExt(doc.filename);
  if (TEXT_PREVIEW_EXTS.has(ext)) return true;
  if (RICH_PREVIEW_EXTS.has(ext)) return true;
  return false;
}

/**
 * Open the original file in DocumentPreviewCore (PDF / DOCX / PPTX / Excel).
 * When false, preview falls back to extracted / UTF-8 text.
 *
 * Omit ``has_original`` (or leave undefined) when unknown — e.g. chat
 * citations — so extension alone can attempt rich preview with a 404 fallback.
 */
export function canRichPreviewKnowledgeDocument(doc: {
  filename?: string;
  has_original?: boolean;
}): boolean {
  if (doc.has_original === false) return false;
  return RICH_PREVIEW_EXTS.has(knowledgeDocumentExt(doc.filename));
}

/** Extension-only rich gate (unknown original); same set as rich preview. */
export function isRichPreviewFilename(filename: string | undefined): boolean {
  return RICH_PREVIEW_EXTS.has(knowledgeDocumentExt(filename));
}
