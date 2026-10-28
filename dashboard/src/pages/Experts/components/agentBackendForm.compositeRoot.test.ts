import { describe, expect, it } from "vitest";

import { buildBackendSpec, parseBackendSpec } from "./agentBackendForm";

/**
 * A composite backend keeps the workspace root on its `default` sub-backend.
 * The editor only has one `root_dir` field, so that field must round-trip
 * through `default.root_dir` — otherwise opening and saving a composite expert
 * silently resets the root to "/" and the agent workspace moves with it.
 */
describe("composite backend root_dir round-trip", () => {
  const composite = {
    type: "composite",
    default: { type: "local_shell", virtual_mode: true, root_dir: "D:/ahui/octop" },
    routes: {
      "/workplace": { type: "named", name: "workplace" },
    },
  };

  it("reads the workspace root from the default sub-backend", () => {
    expect(parseBackendSpec(composite).rootDir).toBe("D:/ahui/octop");
  });

  it("writes the root_dir back onto the default sub-backend", () => {
    expect(
      buildBackendSpec("composite", "local_shell", [], "D:/ahui/octop"),
    ).toMatchObject({
      type: "composite",
      default: {
        type: "local_shell",
        virtual_mode: true,
        root_dir: "D:/ahui/octop",
      },
    });
  });

  it("survives a full round-trip when routes use named backends", () => {
    const parsed = parseBackendSpec(composite);
    const rebuilt = buildBackendSpec(
      parsed.backendChoice,
      parsed.compositeDefault,
      parsed.pathMappings,
      parsed.rootDir,
    );

    expect(rebuilt).toEqual(composite);
  });

  it("falls back to / for a composite without a local default root", () => {
    expect(
      parseBackendSpec({
        type: "composite",
        default: { type: "state" },
        routes: {},
      }).rootDir,
    ).toBe("/");
  });
});

/**
 * `virtual_mode: false` is what lets an expert touch repositories outside its
 * root_dir. The form must round-trip it, otherwise every save from the UI
 * silently puts the sandbox back on.
 */
describe("allow_host_paths round-trip", () => {
  it("defaults to jailed", () => {
    expect(
      buildBackendSpec("local_shell", "local_shell", [], "D:/ahui/octop"),
    ).toMatchObject({ virtual_mode: true });
  });

  it("writes virtual_mode false when the toggle is on", () => {
    expect(
      buildBackendSpec("local_shell", "local_shell", [], "D:/ahui/octop", true),
    ).toEqual({
      type: "local_shell",
      virtual_mode: false,
      root_dir: "D:/ahui/octop",
    });
  });

  it("reads the toggle back from a saved spec", () => {
    expect(
      parseBackendSpec({
        type: "local_shell",
        virtual_mode: false,
        root_dir: "D:/ahui/octop",
      }).allowHostPaths,
    ).toBe(true);
    expect(
      parseBackendSpec({
        type: "local_shell",
        virtual_mode: true,
        root_dir: "D:/ahui/octop",
      }).allowHostPaths,
    ).toBe(false);
  });

  it("carries the toggle onto a composite default", () => {
    const spec = buildBackendSpec("composite", "local_shell", [], "D:/ahui/octop", true);
    expect(spec).toMatchObject({
      type: "composite",
      default: {
        type: "local_shell",
        virtual_mode: false,
        root_dir: "D:/ahui/octop",
      },
    });
    expect(
      parseBackendSpec(spec).allowHostPaths,
    ).toBe(true);
  });
});
