import { test } from "node:test";
import assert from "node:assert/strict";
import { money, nonzero } from "../src/money.ts";

test("large and fractional monetary strings retain exact decimal digits", () => {
  assert.equal(money("999999999999999999.99"), "$999,999,999,999,999,999.99");
  assert.equal(money("1.005"), "$1.01");
  assert.equal(money("-1.005"), "-$1.01");
  assert.equal(money("1E+4"), "$10,000.00");
  assert.equal(money("0.0001"), "$0.00");
});
test("currency precision follows currency formatting without conversion", () => {
  assert.equal(money("1250.5", "JPY"), "¥1,251");
  assert.match(money("1.2345", "KWD"), /1\.235/);
  assert.equal(nonzero("0.0000"), false);
  assert.equal(nonzero("-0E-4"), false);
  assert.equal(nonzero("0.0001"), true);
});
