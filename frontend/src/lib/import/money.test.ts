import { describe, expect, it } from "vitest";
import { compactInrAxis, paiseToString, safeCsvCell, toPaise } from "./money";

describe("BigInt paise helpers", () => {
  it("parses rupees and fractional paise accurately without float drift", () => {
    expect(toPaise("0")).toBe(BigInt(0));
    expect(toPaise("125.5")).toBe(BigInt(12550));
    expect(toPaise("38364422.00")).toBe(BigInt(3836442200));
    expect(toPaise("-6069882.60")).toBe(BigInt(-606988260));
    expect(toPaise("invalid")).toBe(BigInt(0));
  });

  it("formats paise back to exact decimal strings", () => {
    expect(paiseToString(BigInt(0))).toBe("0.00");
    expect(paiseToString(BigInt(5))).toBe("0.05");
    expect(paiseToString(BigInt(-12550))).toBe("-125.50");
    expect(paiseToString(BigInt(4443430460))).toBe("44434304.60");
  });

  it("formats compact INR axis ticks", () => {
    expect(compactInrAxis(BigInt(0))).toBe("₹0");
    expect(compactInrAxis(BigInt(45000))).toBe("₹450");
    expect(compactInrAxis(BigInt(1250000))).toBe("₹12k");
    expect(compactInrAxis(BigInt(15000000))).toBe("₹1.5L");
    expect(compactInrAxis(BigInt(20000000))).toBe("₹2L");
    expect(compactInrAxis(BigInt(3500000000))).toBe("₹3.5Cr");
  });
});

describe("safeCsvCell", () => {
  it("neutralizes formula injection prefixes and quotes special characters", () => {
    expect(safeCsvCell("=SUM(A1:A2)")).toBe("'=SUM(A1:A2)");
    expect(safeCsvCell("+123")).toBe("'+123");
    expect(safeCsvCell("-45")).toBe("'-45");
    expect(safeCsvCell("@cmd")).toBe("'@cmd");
    expect(safeCsvCell('Bran "A", lot 1')).toBe('"Bran ""A"", lot 1"');
    expect(safeCsvCell(1250)).toBe("1250");
  });
});
