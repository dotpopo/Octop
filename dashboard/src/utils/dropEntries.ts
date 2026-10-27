/**
 * Collect every file behind a drag-and-drop, descending into folders.
 *
 * ``DataTransfer.files`` only lists loose files: a dropped folder arrives as a
 * single entry that carries no files at all, which is why folder drops used to
 * do nothing. ``webkitGetAsEntry()`` exposes the directory tree instead, so the
 * tree has to be walked by hand.
 */

/** A dropped file plus its path relative to the drop root. */
export interface DroppedFile {
  file: File;
  /** Relative path including the filename, always ``/``-separated. */
  path: string;
}

/** Safety valve: a huge folder tree must not stall the page. */
export const MAX_DROPPED_FILES = 500;

function entryFile(entry: FileSystemFileEntry): Promise<File> {
  return new Promise((resolve, reject) => entry.file(resolve, reject));
}

function readBatch(
  reader: FileSystemDirectoryReader,
): Promise<FileSystemEntry[]> {
  return new Promise((resolve, reject) => reader.readEntries(resolve, reject));
}

async function walkEntry(
  entry: FileSystemEntry,
  parentPath: string,
  out: DroppedFile[],
  limit: number,
): Promise<void> {
  if (out.length >= limit) return;
  const path = parentPath ? `${parentPath}/${entry.name}` : entry.name;

  if (entry.isFile) {
    try {
      out.push({ file: await entryFile(entry as FileSystemFileEntry), path });
    } catch {
      // Unreadable entry (permissions, file vanished) — skip it, keep walking.
    }
    return;
  }
  if (!entry.isDirectory) return;

  const reader = (entry as FileSystemDirectoryEntry).createReader();
  for (;;) {
    if (out.length >= limit) return;
    // Chrome returns at most 100 entries per call; keep reading until empty.
    const batch = await readBatch(reader);
    if (batch.length === 0) break;
    for (const child of batch) {
      if (out.length >= limit) return;
      await walkEntry(child, path, out, limit);
    }
  }
}

/**
 * Resolve a drop into a flat list of files with relative paths.
 *
 * Falls back to ``dataTransfer.files`` when the entries API is unavailable
 * (or the drag carried no real entries), so plain file drops keep working.
 */
export async function collectDroppedFiles(
  dataTransfer: DataTransfer | null,
  limit: number = MAX_DROPPED_FILES,
): Promise<{ files: DroppedFile[]; truncated: boolean }> {
  if (!dataTransfer) return { files: [], truncated: false };

  const entries: FileSystemEntry[] = [];
  for (const item of Array.from(dataTransfer.items ?? [])) {
    if (item.kind !== "file") continue;
    const entry = item.webkitGetAsEntry?.();
    if (entry) entries.push(entry);
  }

  if (entries.length === 0) {
    const files = Array.from(dataTransfer.files ?? []).map((file) => ({
      file,
      path: file.webkitRelativePath || file.name,
    }));
    return {
      files: files.slice(0, limit),
      truncated: files.length > limit,
    };
  }

  const files: DroppedFile[] = [];
  for (const entry of entries) {
    await walkEntry(entry, "", files, limit);
    if (files.length >= limit) break;
  }
  return { files, truncated: files.length >= limit };
}

/** Join a knowledge-base folder with a dropped relative path (keeps nesting). */
export function joinDroppedPath(baseFolder: string, relativePath: string): string {
  const parts = String(relativePath ?? "")
    .replaceAll("\\", "/")
    .split("/")
    .filter((part) => part && part !== "." && part !== "..");
  const base = String(baseFolder ?? "")
    .replaceAll("\\", "/")
    .split("/")
    .filter((part) => part && part !== "." && part !== "..");
  return [...base, ...parts].join("/");
}
