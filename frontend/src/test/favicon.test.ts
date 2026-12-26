import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// #289: the tab icon holds 16, 32 and 48 px images with transparent backgrounds.
// Each image is an uncompressed 32-bit bitmap: a 40-byte header, then BGRA pixels.
const HEADER_BYTES = 40;

const file = readFileSync(path.resolve(__dirname, "../../public/favicon.ico"));

// An .ico file starts with a 6-byte header, then one 16-byte entry per image.
// A stored width or height of 0 means 256.
const entries = Array.from({ length: file.readUInt16LE(4) }, (_, index) => {
  const at = 6 + index * 16;
  const offset = file.readUInt32LE(at + 12);
  return {
    width: file.readUInt8(at) || 256,
    height: file.readUInt8(at + 1) || 256,
    image: file.subarray(offset, offset + file.readUInt32LE(at + 8)),
  };
});

describe("favicon.ico", () => {
  it("lists 16, 32 and 48 px images", () => {
    expect(file.readUInt16LE(2)).toBe(1); // 1 = icon
    expect(entries.map(({ width, height }) => [width, height])).toEqual([
      [16, 16],
      [32, 32],
      [48, 48],
    ]);
  });

  it.each([16, 32, 48])("holds a %i px image with a transparent background", (size) => {
    const image = entries.find(({ width }) => width === size)?.image;
    if (!image) throw new Error(`favicon.ico has no ${size} px image`);

    expect(image.readUInt32LE(0)).toBe(HEADER_BYTES);
    expect(image.readInt32LE(4)).toBe(size);
    expect(image.readInt32LE(8)).toBe(size * 2); // the height counts the mask too
    expect(image.readUInt16LE(14)).toBe(32); // bits per pixel

    const alpha = (x: number, y: number) => image.readUInt8(HEADER_BYTES + (y * size + x) * 4 + 3);
    const last = size - 1;
    expect([alpha(0, 0), alpha(last, 0), alpha(0, last), alpha(last, last)]).toEqual([0, 0, 0, 0]);
    expect(alpha(size / 2, size / 2)).toBe(255);
  });
});
