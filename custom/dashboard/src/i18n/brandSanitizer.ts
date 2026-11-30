export const ZERON_BRAND_NAME = "ZERON 薪莫愁";

/**
 * Single-pass, zero-lookbehind regex that preserves technical spans (fenced code
 * blocks, inline code, URLs, HTTP headers, ENV vars, file paths, CLI commands,
 * hyphenated/underscored identifiers, and third-party product names like OctopBot)
 * while matching ONLY standalone user-facing brand references to `Octop` (and
 * uppercase `OCTOP` immediately preceding `主机`).
 */
const BRAND_SANITIZE_PATTERN = new RegExp(
  [
    // 1) Fenced code blocks & inline backtick spans
    "```[\\s\\S]*?```",
    "`[^`]+`",
    // 2) Full HTTP(S) URLs
    "https?:\\/\\/\\S+",
    // 3) Technical HTTP headers & environment variables
    "X-Octop-[A-Za-z0-9-]+",
    "OCTOP_[A-Z0-9_]+",
    // 4) File paths & home/config locations containing octop
    "(?:~|[A-Za-z]:|%[A-Z_]+%|\\$env:[A-Z_]+)?[\\\\/]\\.octop[^\\s\"'\\)\\]），。；;]*",
    // 5) Lowercase CLI/package/domain/config identifiers (octop-gateway, octop[browser], octop.db, octop run, etc.)
    "[A-Za-z0-9_./\\\\:=-]*octop[A-Za-z0-9_./\\\\\\[\\]-]*",
    // 6) Mixed-case compound identifiers (OctopBot, Octop-foo, Octop.cloud, foo-Octop)
    "[A-Za-z0-9_./\\\\:=-]+Octop[A-Za-z0-9_./\\\\\\[\\]-]*",
    "Octop(?:[A-Za-z0-9_/\\[\\]-]+|\\.[A-Za-z0-9]+)",
    // 7) Standalone user-facing brand word `Octop` (capture group 1)
    "(Octop)",
    // 8) Chinese-context uppercase `OCTOP` before `主机` (capture group 2)
    "(OCTOP)(?=\\s*主机)",
  ].join("|"),
  "g",
);

/**
 * Replace user-facing brand mentions of `Octop` with `ZERON 薪莫愁` while strictly
 * preserving CLI commands, packages, env vars, HTTP headers, file paths, and URLs.
 */
export function sanitizeBrandString(text: string): string {
  if (!text || (!text.includes("Octop") && !text.includes("OCTOP"))) {
    return text;
  }
  return text.replace(
    BRAND_SANITIZE_PATTERN,
    (match, brandOctop: string | undefined, upperHost: string | undefined) => {
      if (brandOctop || upperHost) {
        return ZERON_BRAND_NAME;
      }
      return match;
    },
  );
}

/**
 * Recursively sanitize an i18next resource bundle object without mutating the
 * original input reference.
 */
export function sanitizeResourceTree<T>(node: T): T {
  if (typeof node === "string") {
    return sanitizeBrandString(node) as unknown as T;
  }
  if (Array.isArray(node)) {
    return node.map((item) => sanitizeResourceTree(item)) as unknown as T;
  }
  if (node !== null && typeof node === "object") {
    const out: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(
      node as Record<string, unknown>,
    )) {
      out[key] = sanitizeResourceTree(value);
    }
    return out as T;
  }
  return node;
}
