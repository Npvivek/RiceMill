import { describe, expect, it } from "vitest";
import { CMR_LIFECYCLE, GLOSSARY_TERMS, PORTAL_HOME_URL, PORTAL_LINKS, WEEKLY_EXPORT_IDS } from "./glossary";

describe("CMR portal glossary and links", () => {
  it("keeps portal link IDs unique and restricted to HTTPS AP portal URLs", () => {
    const ids = PORTAL_LINKS.map((link) => link.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(PORTAL_HOME_URL.startsWith("https://paddyprocurement.ap.gov.in/")).toBe(true);
    for (const link of PORTAL_LINKS) {
      expect(link.url.startsWith("https://paddyprocurement.ap.gov.in/")).toBe(true);
      expect(link.keyColumns.length).toBeGreaterThan(0);
    }
  });

  it("maps every weekly export ID to a real portal link", () => {
    const linkIds = new Set(PORTAL_LINKS.map((link) => link.id));
    for (const id of WEEKLY_EXPORT_IDS) {
      expect(linkIds.has(id)).toBe(true);
    }
  });

  it("keeps lifecycle steps sequential and glossary entries populated", () => {
    expect(CMR_LIFECYCLE.map((stage) => stage.step)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(GLOSSARY_TERMS.length).toBeGreaterThanOrEqual(10);
    for (const entry of GLOSSARY_TERMS) {
      expect(entry.term.trim().length).toBeGreaterThan(0);
      expect(entry.plainEnglish.trim().length).toBeGreaterThan(0);
      expect(entry.businessImpact.trim().length).toBeGreaterThan(0);
    }
  });
});
