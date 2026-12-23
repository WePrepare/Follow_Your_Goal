/**
 * The goal card's pace line (src/lib/pace.ts). Run: npm test.
 */
import assert from "node:assert/strict";

import { paceLine } from "../src/lib/pace.ts";

const today = new Date("2026-12-21T10:00:00");
const day = (iso: string) => iso;

// 21 Dec live run, #102: 406 h in 3 weeks was "about 159 h a week, against the 6 you planned".
const far = paceLine(406, "2027-01-08", 6, today, day);
assert.ok(!/159 h a week/.test(far), far);
assert.ok(!/you planned/.test(far), far);
assert.match(far, /about 15 h fits at 6 h a week/);
// 24 Dec audit, A40: the whole goal's hours never lead the line on day one.
assert.ok(!/406 h/.test(far), far);

assert.match(paceLine(12, "2027-01-08", 6, today, day), /within the 6 h a week/);
assert.match(paceLine(25, "2027-01-08", 6, today, day), /about 10 h a week would cover it/);
assert.equal(paceLine(0, "2027-01-08", 6, today, day), "");
console.log("pace: ok");
