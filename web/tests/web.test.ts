import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, withWakeRetry } from "@/lib/api";
import { formatDay, indiaDay, reasonText, windowText } from "@/lib/format";
import { areaHectares, type Corner, crossesItself, distanceM, toBoundary, toCorners } from "@/lib/geo";
import en from "@/messages/en.json";
import hi from "@/messages/hi.json";

const SQUARE: Corner[] = [
  [80.2, 26.4],
  [80.202, 26.4],
  [80.202, 26.4018],
  [80.2, 26.4018],
];

function files(folder: string, ending: string): string[] {
  return readdirSync(folder, { recursive: true, encoding: "utf8" })
    .filter((name) => name.endsWith(ending) && !name.includes("node_modules"))
    .map((name) => readFileSync(join(folder, name), "utf8"));
}

describe("messages", () => {
  it("has the same keys and the same blanks in both languages", () => {
    expect(Object.keys(hi)).toEqual(Object.keys(en));
    for (const [key, text] of Object.entries(en)) {
      const blanks = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort();
      expect(blanks(hi[key as keyof typeof hi]), key).toEqual(blanks(text));
    }
  });

  it("has a text for every reason and error the backend can send", () => {
    const python = [...files("../backend/src", ".py"), ...files("../soil_model/src", ".py")].join("\n");
    const reasons = [...python.matchAll(/Reason\(\s*"([a-z_]+)"/g)].map((m) => `reason.${m[1]}`);
    const errors = [...python.matchAll(/code, title, status = \(?\s*"([a-z_]+)"/g)];
    expect(reasons.length).toBeGreaterThan(10);
    expect(errors.length).toBeGreaterThan(15);
    for (const key of [...reasons, ...errors.map((m) => `error.${m[1]}`)]) {
      expect(en, key).toHaveProperty([key]);
    }
  });
});

describe("shapes", () => {
  it("measures the area as the server does", () => {
    expect(areaHectares(SQUARE)).toBeGreaterThan(3.9);
    expect(areaHectares(SQUARE)).toBeLessThan(4.1);
    expect(areaHectares([])).toBe(0);
  });
  it("notices crossing lines", () => {
    expect(crossesItself(SQUARE)).toBe(false);
    expect(crossesItself([SQUARE[0]!, SQUARE[2]!, SQUARE[1]!, SQUARE[3]!])).toBe(true);
  });
  it("closes the shape and opens it again", () => {
    expect(toBoundary(SQUARE).coordinates[0]).toHaveLength(5);
    expect(toCorners(toBoundary(SQUARE))).toEqual(SQUARE);
  });
  it("measures steps in metres", () => {
    expect(distanceM([80, 26], [80, 26.001])).toBeCloseTo(111.2, 0);
  });
});

describe("dates and reasons", () => {
  it("uses the day in India", () => {
    expect(indiaDay(0, new Date("2026-12-24T19:00:00Z"))).toBe("2026-12-25");
    expect(indiaDay(1, new Date("2026-12-24T19:00:00Z"))).toBe("2026-12-24");
  });
  it("writes one day or a span", () => {
    expect(windowText("2026-12-25", "2026-12-25", "2026-12-25", "en")).toBe("today");
    expect(windowText("2026-12-25", "2026-12-28", "2026-12-25", "en")).toMatch(/^today to .*28/);
    expect(formatDay("2026-12-28", "hi")).toContain("दिस");
  });
  it("fills in the numbers", () => {
    expect(reasonText({ code: "no_rain", values: { days: 12 } }, "en")).toContain("12 days");
  });
});

describe("requests", () => {
  afterEach(() => vi.unstubAllGlobals());
  const answer = (status: number, body: unknown) =>
    vi.stubGlobal("fetch", async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/problem+json" },
      }),
    );

  it("turns a refusal into its code", async () => {
    answer(422, { code: "date_invalid" });
    await expect(apiFetch("/x")).rejects.toMatchObject({ code: "date_invalid", status: 422 });
  });
  it("waits while the database wakes, and only then", async () => {
    const waiting: boolean[] = [];
    let calls = 0;
    const action = async () => {
      if (++calls < 3) throw new ApiError("starting_up", 503);
      return "ready";
    };
    await expect(withWakeRetry(action, (w) => waiting.push(w), 1)).resolves.toBe("ready");
    expect(waiting).toEqual([true, true, false]);
    const broken = vi.fn(async () => {
      throw new ApiError("error", 500);
    });
    await expect(withWakeRetry(broken, undefined, 1)).rejects.toThrow("error");
    expect(broken).toHaveBeenCalledTimes(1);
  });
});
