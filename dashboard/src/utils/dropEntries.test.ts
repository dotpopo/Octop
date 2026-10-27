import { describe, expect, it } from "vitest";

import {
  collectDroppedFiles,
  joinDroppedPath,
} from "./dropEntries";

/** Minimal stand-in for the FileSystemEntry tree a browser hands to a drop. */
function fileEntry(name: string, body = "x"): FileSystemEntry {
  return {
    isFile: true,
    isDirectory: false,
    name,
    file: (onOk: (file: File) => void) => onOk(new File([body], name)),
  } as unknown as FileSystemEntry;
}

/**
 * Directory entry whose reader returns ``children`` in batches of ``batchSize``
 * (Chrome caps at 100 per call and expects repeated reads until empty).
 */
function dirEntry(
  name: string,
  children: FileSystemEntry[],
  batchSize = 2,
): FileSystemEntry {
  let offset = 0;
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader: () => ({
      readEntries: (onOk: (entries: FileSystemEntry[]) => void) => {
        const batch = children.slice(offset, offset + batchSize);
        offset += batch.length;
        onOk(batch);
      },
    }),
  } as unknown as FileSystemEntry;
}

function dataTransferOf(entries: FileSystemEntry[]): DataTransfer {
  return {
    items: entries.map((entry) => ({
      kind: "file",
      webkitGetAsEntry: () => entry,
    })),
    files: [],
  } as unknown as DataTransfer;
}

function plainDataTransfer(files: File[]): DataTransfer {
  return {
    items: [],
    files,
  } as unknown as DataTransfer;
}

describe("collectDroppedFiles", () => {
  it("walks nested folders and keeps the relative path", async () => {
    const tree = dirEntry("docs", [
      fileEntry("readme.md"),
      dirEntry("sub", [fileEntry("note.txt"), fileEntry("data.csv")]),
      fileEntry("image.png"),
    ]);
    const { files, truncated } = await collectDroppedFiles(
      dataTransferOf([tree]),
    );
    expect(truncated).toBe(false);
    expect(files.map((entry) => entry.path).sort()).toEqual([
      "docs/image.png",
      "docs/readme.md",
      "docs/sub/data.csv",
      "docs/sub/note.txt",
    ]);
    // 每个条目都带着可上传的 File 对象
    expect(files.every((entry) => entry.file instanceof File)).toBe(true);
  });

  it("keeps reading until readEntries returns an empty batch", async () => {
    // 5 个子项、每批 2 个 → 需要 3 次读取（最后一批为空）才能拿全
    const tree = dirEntry(
      "many",
      [
        fileEntry("a.md"),
        fileEntry("b.md"),
        fileEntry("c.md"),
        fileEntry("d.md"),
        fileEntry("e.md"),
      ],
      2,
    );
    const { files } = await collectDroppedFiles(dataTransferOf([tree]));
    expect(files).toHaveLength(5);
  });

  it("handles loose files dropped next to a folder", async () => {
    const { files } = await collectDroppedFiles(
      dataTransferOf([fileEntry("loose.md"), dirEntry("dir", [fileEntry("in.md")])]),
    );
    expect(files.map((entry) => entry.path).sort()).toEqual([
      "dir/in.md",
      "loose.md",
    ]);
  });

  it("falls back to dataTransfer.files without the entries API", async () => {
    const { files } = await collectDroppedFiles(
      plainDataTransfer([new File(["x"], "a.md"), new File(["y"], "b.pdf")]),
    );
    expect(files.map((entry) => entry.path)).toEqual(["a.md", "b.pdf"]);
  });

  it("stops at the limit and reports truncation", async () => {
    const tree = dirEntry(
      "big",
      [fileEntry("1.md"), fileEntry("2.md"), fileEntry("3.md")],
      10,
    );
    const { files, truncated } = await collectDroppedFiles(
      dataTransferOf([tree]),
      2,
    );
    expect(files).toHaveLength(2);
    expect(truncated).toBe(true);
  });

  it("returns nothing for a null transfer", async () => {
    expect(await collectDroppedFiles(null)).toEqual({
      files: [],
      truncated: false,
    });
  });
});

describe("joinDroppedPath", () => {
  it("joins the current folder with the dropped tree", () => {
    expect(joinDroppedPath("", "a/b.md")).toBe("a/b.md");
    expect(joinDroppedPath("reports", "a/b.md")).toBe("reports/a/b.md");
    expect(joinDroppedPath("reports", "b.md")).toBe("reports/b.md");
  });

  it("normalises separators and drops traversal segments", () => {
    expect(joinDroppedPath("", "a\\b\\c.md")).toBe("a/b/c.md");
    expect(joinDroppedPath("x", "../etc/passwd")).toBe("x/etc/passwd");
    expect(joinDroppedPath("x/", "/y/./z.md")).toBe("x/y/z.md");
  });
});
