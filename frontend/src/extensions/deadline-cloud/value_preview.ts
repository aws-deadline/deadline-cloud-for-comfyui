// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// The values the Int Values, Float Values and Text Values nodes produce, and the preview line each
// node shows. They follow src/deadline/comfyui_submitter/values.py, which the nodes run, so the
// preview says what a run makes. This module imports nothing, so it runs in Node for the tests.

export const RANGE = "Range";
export const LIST = "List";
// The whole numbers Int Values takes: 64-bit seeds, as KSampler's seed takes them, and negative
// 64-bit numbers.
export const MIN_INT = -(2n ** 63n);
export const MAX_INT = 2n ** 64n - 1n;
// The most values one node makes.
export const MAX_VALUES = 100_000;
// Combine Values' inputs and outputs, a to p.
export const COMBINE_NAMES = "abcdefghijklmnop".split("");
// A preview shows every value up to this many, and otherwise the first few and the last.
const SHOWN_VALUES = 7;

const INT = /^[+-]?[0-9]+$/;
const FLOAT = /^[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/;
const LINE_BREAK = /\r\n|\r|\n/;
const BLANK = /^[ \t]*$/;

// Strips spaces and tabs only, as values.py does with strip(" \t").
function trimBlanks(text: string): string {
  return text.replace(/^[ \t]+|[ \t]+$/g, "");
}

function listItems(text: unknown, what: string): string[] {
  if (typeof text !== "string") {
    throw new Error(`${what}: values must be text.`);
  }
  if (!trimBlanks(text)) {
    throw new Error(`${what} has no values. Type them separated by commas, such as 1, 2, 3.`);
  }
  const items = text.split(",").map(trimBlanks);
  if (items.some((item) => !item)) {
    throw new Error(`${what} has an empty value between commas.`);
  }
  return items;
}

function checkCount(count: bigint | number, what: string) {
  if (BigInt(count) > BigInt(MAX_VALUES)) {
    throw new Error(
      `${what} makes ${BigInt(count).toLocaleString("en-US")} values, over the limit of ${MAX_VALUES.toLocaleString("en-US")}.`
    );
  }
}

function abs(value: bigint): bigint {
  return value < 0n ? -value : value;
}

// The whole numbers of an Int Values node, or an Error with what's wrong.
export function intValues(mode: unknown, start: unknown, end: unknown, step: unknown, values: unknown): bigint[] {
  const what = "Int Values";
  let numbers: bigint[];
  if (mode === LIST) {
    numbers = listItems(values, what).map((item) => {
      if (!INT.test(item)) {
        throw new Error(`${what}: '${item}' isn't a whole number.`);
      }
      return BigInt(item);
    });
    checkCount(numbers.length, what);
  } else if (mode === RANGE) {
    const parts: Record<string, unknown> = { start, end, step };
    const whole: Record<string, bigint> = {};
    for (const [name, value] of Object.entries(parts)) {
      if (typeof value !== "number" || !Number.isInteger(value)) {
        throw new Error(`${what}: ${name} must be a whole number.`);
      }
      whole[name] = BigInt(value);
    }
    if (whole.step < 1n) {
      throw new Error(`${what}: step must be at least 1.`);
    }
    const count = abs(whole.end - whole.start) / whole.step + 1n;
    checkCount(count, what);
    const direction = whole.end >= whole.start ? 1n : -1n;
    numbers = Array.from({ length: Number(count) }, (_, index) => whole.start + direction * whole.step * BigInt(index));
  } else {
    throw new Error(`${what}: mode must be Range or List, not '${String(mode)}'.`);
  }
  for (const number of numbers) {
    if (number < MIN_INT || number > MAX_INT) {
      throw new Error(`${what}: ${number} is outside the 64-bit range that seeds use.`);
    }
  }
  return numbers;
}

// A float as an exact decimal: mantissa × 10^exponent, from the shortest text that reads back as
// the same float, as values.py reads it with repr().
interface Decimal {
  mantissa: bigint;
  exponent: number;
}

function toDecimal(value: number): Decimal {
  const [digits, power] = value.toExponential().split("e");
  const [whole, fraction = ""] = digits.split(".");
  return { mantissa: BigInt(whole + fraction), exponent: Number(power) - fraction.length };
}

function scaled(value: Decimal, exponent: number): bigint {
  return value.mantissa * 10n ** BigInt(value.exponent - exponent);
}

// The float nearest an exact decimal, as Python's int / int division gives it.
function toFloat(mantissa: bigint, exponent: number): number {
  return Number(`${mantissa}e${exponent}`);
}

// The numbers of a Float Values node, or an Error with what's wrong. A range is worked out in
// decimal, so 5.0 to 8.0 in steps of 0.5 is exactly 7 values.
export function floatValues(mode: unknown, start: unknown, end: unknown, step: unknown, values: unknown): number[] {
  const what = "Float Values";
  let numbers: number[];
  if (mode === LIST) {
    numbers = listItems(values, what).map((item) => {
      const number = FLOAT.test(item) ? Number(item) : NaN;
      if (!Number.isFinite(number)) {
        throw new Error(`${what}: '${item}' isn't a number.`);
      }
      return number;
    });
    checkCount(numbers.length, what);
  } else if (mode === RANGE) {
    const parts: Record<string, unknown> = { start, end, step };
    const decimals: Record<string, Decimal> = {};
    for (const [name, value] of Object.entries(parts)) {
      if (typeof value !== "number" || !Number.isFinite(value)) {
        throw new Error(`${what}: ${name} must be a number.`);
      }
      decimals[name] = toDecimal(value);
    }
    const exponent = Math.min(...Object.values(decimals).map((decimal) => decimal.exponent));
    const first = scaled(decimals.start, exponent);
    const last = scaled(decimals.end, exponent);
    const size = scaled(decimals.step, exponent);
    if (size <= 0n) {
      throw new Error(`${what}: step must be more than 0.`);
    }
    const count = abs(last - first) / size + 1n;
    checkCount(count, what);
    const direction = last >= first ? 1n : -1n;
    numbers = Array.from({ length: Number(count) }, (_, index) => toFloat(first + direction * size * BigInt(index), exponent));
  } else {
    throw new Error(`${what}: mode must be Range or List, not '${String(mode)}'.`);
  }
  // -0.0 reads the same as 0.0.
  return numbers.map((number) => number + 0);
}

// The lines of a Text Values node, one value each. Blank lines are skipped.
export function textValues(values: unknown): string[] {
  const what = "Text Values";
  if (typeof values !== "string") {
    throw new Error(`${what}: values must be text.`);
  }
  const lines = values.split(LINE_BREAK).filter((line) => !BLANK.test(line));
  if (!lines.length) {
    throw new Error(`${what} has no values. Type one value on each line.`);
  }
  checkCount(lines.length, what);
  return lines;
}

// A float as file names and Deadline Cloud monitor show it, as Python's repr() writes it, always
// with a decimal point: 5.0, 6.5, 0.0001, 1.0e-05, 1.0e+16.
export function formatFloat(value: number): string {
  if (!Number.isFinite(value)) {
    return String(value);
  }
  const number = value + 0;
  const sign = number < 0 ? "-" : "";
  const [digits, power] = Math.abs(number).toExponential().split("e");
  const significant = digits.replace(".", "");
  const exponent = Number(power);
  let mantissa: string;
  if (exponent < -4 || exponent >= 16) {
    mantissa = significant.length > 1 ? `${significant[0]}.${significant.slice(1)}` : `${significant}.0`;
    const shown = String(Math.abs(exponent)).padStart(2, "0");
    return `${sign}${mantissa}e${exponent < 0 ? "-" : "+"}${shown}`;
  }
  const point = exponent + 1;
  if (point <= 0) {
    mantissa = `0.${"0".repeat(-point)}${significant}`;
  } else if (point >= significant.length) {
    mantissa = `${significant}${"0".repeat(point - significant.length)}.0`;
  } else {
    mantissa = `${significant.slice(0, point)}.${significant.slice(point)}`;
  }
  return sign + mantissa;
}

function plural(count: number | bigint, noun: string): string {
  const shown = typeof count === "bigint" ? count.toLocaleString("en-US") : count.toLocaleString("en-US");
  return `${shown} ${noun}${count === 1 || count === 1n ? "" : "s"}`;
}

// "4 values: 1, 2, 3, 4", shortened to the first few and the last for long lists.
export function listPreview(shown: string[]): string {
  const values =
    shown.length <= SHOWN_VALUES
      ? shown.join(", ")
      : `${shown.slice(0, 3).join(", ")}, …, ${shown[shown.length - 1]}`;
  return `${plural(shown.length, "value")}: ${values}`;
}

// What an Int Values node's preview line says.
export function intPreview(mode: unknown, start: unknown, end: unknown, step: unknown, values: unknown): string {
  try {
    return listPreview(intValues(mode, start, end, step, values).map(String));
  } catch (error) {
    return messageOf(error);
  }
}

// What a Float Values node's preview line says.
export function floatPreview(mode: unknown, start: unknown, end: unknown, step: unknown, values: unknown): string {
  try {
    return listPreview(floatValues(mode, start, end, step, values).map(formatFloat));
  } catch (error) {
    return messageOf(error);
  }
}

// What a Text Values node's preview line says: its lines by number, as file names show them.
export function textPreview(values: unknown): string {
  try {
    const count = textValues(values).length;
    return count === 1 ? "1 value: line 1" : `${plural(count, "value")}: lines 1–${count}`;
  } catch (error) {
    return messageOf(error);
  }
}

// What a Combine Values node's preview line says, from the number of values of each connected
// list, or null for a list whose number isn't known until it runs.
export function combinePreview(counts: (number | null)[]): string {
  if (!counts.length) {
    return "Connect two or more lists";
  }
  const shown = counts.map((count) => (count === null ? "?" : count.toLocaleString("en-US")));
  if (counts.some((count) => count === null)) {
    return `${shown.join(" × ")} combinations`;
  }
  const total = counts.reduce((product, count) => product! * count!, 1)!;
  if (counts.length === 1) {
    return plural(total, "combination");
  }
  return `${shown.join(" × ")} = ${plural(total, "combination")}`;
}

// How many values a value node makes, or null when its widgets don't make any.
export function valueCount(classType: string, widgets: Record<string, unknown>): number | null {
  try {
    const { mode, start, end, step, values } = widgets;
    if (classType === "DeadlineIntValues") {
      return intValues(mode, start, end, step, values).length;
    }
    if (classType === "DeadlineFloatValues") {
      return floatValues(mode, start, end, step, values).length;
    }
    if (classType === "DeadlineTextValues") {
      return textValues(values).length;
    }
  } catch {
    return null;
  }
  return null;
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
