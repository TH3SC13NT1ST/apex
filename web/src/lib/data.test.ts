import { describe, expect, it } from "vitest";
import box from "./__fixtures__/encrypted.json";
import { decryptBox, deriveKey } from "./data";

// The fixture was encrypted by src/export_site.py (with fewer PBKDF2 rounds to keep the test fast).
function b64(s: string) {
  return Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
}

describe("browser decryption of Python-encrypted data", () => {
  it("decrypts with the right passphrase", async () => {
    const key = await deriveKey("correct horse battery staple", b64(box.salt), box.rounds);
    expect(await decryptBox(box as any, key)).toEqual({ hello: "apex", n: [1, 2, 3] });
  });
  it("fails with the wrong passphrase", async () => {
    const key = await deriveKey("wrong", b64(box.salt), box.rounds);
    await expect(decryptBox(box as any, key)).rejects.toThrow();
  });
});
