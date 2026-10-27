import { describe, expect, it } from "vitest";
import { normalizeUrl } from "./normalizeUrl";

describe("normalizeUrl", () => {
  it("returns empty for empty / blank input", () => {
    expect(normalizeUrl("")).toBe("");
    expect(normalizeUrl("   ")).toBe("");
  });

  it("prefixes bare hosts with https", () => {
    expect(normalizeUrl("baidu.com")).toBe("https://baidu.com");
    expect(normalizeUrl("example.com/a?q=1")).toBe("https://example.com/a?q=1");
  });

  it("preserves absolute http(s) and file URLs", () => {
    expect(normalizeUrl("http://x.com/")).toBe("http://x.com/");
    expect(normalizeUrl("https://x.com/")).toBe("https://x.com/");
    expect(normalizeUrl("HTTPS://x.com/")).toBe("HTTPS://x.com/");
    expect(normalizeUrl("file:///d:/x.html")).toBe("file:///d:/x.html");
    expect(normalizeUrl("FILE://server/share")).toBe("FILE://server/share");
  });

  it("rewrites protocol-relative URLs to https", () => {
    expect(normalizeUrl("//baidu.com")).toBe("https://baidu.com");
    expect(normalizeUrl("//example.com/path?q=1")).toBe(
      "https://example.com/path?q=1",
    );
  });

  it("rejects non-http schemes with ://", () => {
    expect(normalizeUrl("ftp://x.com")).toBe("");
    expect(normalizeUrl("javascript:alert(1)")).toBe(
      "https://javascript:alert(1)",
    );
    expect(normalizeUrl("chrome://settings")).toBe("");
  });

  it("maps local / LAN hosts to http (no TLS there)", () => {
    expect(normalizeUrl("localhost:8088")).toBe("http://localhost:8088");
    expect(normalizeUrl("127.0.0.1:3000/admin")).toBe(
      "http://127.0.0.1:3000/admin",
    );
    expect(normalizeUrl("0.0.0.0:8088")).toBe("http://0.0.0.0:8088");
    expect(normalizeUrl("[::1]:8088")).toBe("http://[::1]:8088");
    expect(normalizeUrl("192.168.1.5")).toBe("http://192.168.1.5");
    expect(normalizeUrl("10.1.2.3:8080/x")).toBe("http://10.1.2.3:8080/x");
    expect(normalizeUrl("172.16.0.9")).toBe("http://172.16.0.9");
    expect(normalizeUrl("172.31.255.255")).toBe("http://172.31.255.255");
    expect(normalizeUrl("printer.local")).toBe("http://printer.local");
    expect(normalizeUrl("host.docker.internal:8088")).toBe(
      "http://host.docker.internal:8088",
    );
  });

  it("does not treat public IPs as local", () => {
    expect(normalizeUrl("8.8.8.8")).toBe("https://8.8.8.8");
    expect(normalizeUrl("172.32.0.1")).toBe("https://172.32.0.1");
    expect(normalizeUrl("localhost.evil.com")).toBe(
      "https://localhost.evil.com",
    );
  });

  it("maps Windows drive paths to file URLs", () => {
    expect(normalizeUrl("d:/shared/x.html")).toBe("file:///d:/shared/x.html");
    expect(normalizeUrl("D:\\shared\\x.html")).toBe("file:///D:/shared/x.html");
    expect(normalizeUrl("C:/")).toBe("file:///C:/");
    // UNC / bare backslash paths are not file URLs in the backend either —
    // parity with octop.infra.utils.url.normalize_nav_url is the point.
    expect(normalizeUrl("\\\\server\\share")).toBe("https://\\\\server\\share");
  });

  it("maps POSIX absolute paths to file URLs", () => {
    expect(normalizeUrl("/var/www/index.html")).toBe(
      "file:///var/www/index.html",
    );
    expect(normalizeUrl("\\etc\\hosts")).toBe("https://\\etc\\hosts");
  });
});
