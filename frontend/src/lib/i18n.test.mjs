import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import ts from "typescript";
import { en } from "../locales/en.ts";
import { currentLanguage, setLanguage, t, translateMessage } from "./i18n.ts";

const korean = /[가-힣]/;
/** Column names matched in Korean weather files, never shown. */
const dataOnly = new Set([
  "고도",
  "고도m",
  "기압",
  "기온",
  "동쪽바람",
  "북쪽바람",
  "풍속",
  "풍향",
]);
const root = new URL("../", import.meta.url);
const sources = readdirSync(fileURLToPath(root), { recursive: true })
  .map((name) => name.replaceAll("\\", "/"))
  .filter((name) => /\.tsx?$/.test(name))
  .filter((name) => !name.startsWith("locales/") && name !== "lib/i18n.ts");

/** Korean literals are catalogue keys; Korean anywhere else cannot translate. */
function scan(name) {
  const text = readFileSync(new URL(name, root), "utf8");
  const kind = name.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const file = ts.createSourceFile(name, text, 99, true, kind);
  const keys = [];
  const loose = [];
  const isTranslated = (node) =>
    ts.isCallExpression(node.parent) &&
    node.parent.expression.getText(file) === "t";
  const inFunction = (node) => {
    for (let at = node.parent; at; at = at.parent)
      if (ts.isFunctionLike(at)) return true;
    return false;
  };
  const visit = (node) => {
    if (ts.isStringLiteral(node) && korean.test(node.text)) {
      if (isColumnName(node)) return;
      keys.push(node.text);
      if (inFunction(node) && !isTranslated(node) && !isFallback(node))
        loose.push(node.text);
    } else if (
      (ts.isJsxText(node) || ts.isTemplateLiteralToken(node)) &&
      korean.test(node.text)
    )
      loose.push(node.text.trim());
    ts.forEachChild(node, visit);
  };
  const isColumnName = (node) =>
    name === "lib/weather.ts" &&
    dataOnly.has(node.text) &&
    ts.isArrayLiteralExpression(node.parent);
  // t(labels[key] || "기본값") translates its fallback too.
  const isFallback = (node) =>
    ts.isBinaryExpression(node.parent) && isTranslated(node.parent);
  visit(file);
  return { keys, loose: loose.map((item) => `${name}: ${item}`) };
}

const scanned = sources.map(scan);
const keys = new Set(scanned.flatMap((item) => item.keys));
const placeholders = (text) => (text.match(/\{\d+\}/g) || []).sort().join();

test("Korean UI text always goes through t()", () => {
  assert.deepEqual(
    scanned.flatMap((item) => item.loose),
    [],
  );
});

test("English covers every UI string with the same placeholders", () => {
  assert.deepEqual(
    [...keys].filter((key) => !Object.hasOwn(en, key)),
    [],
  );
  assert.deepEqual(
    Object.keys(en).filter((key) => !keys.has(key)),
    [],
    "unused translations",
  );
  for (const [key, value] of Object.entries(en)) {
    assert.equal(placeholders(value), placeholders(key), key);
    assert.doesNotMatch(value, korean, key);
  }
});

test("switching the language changes output; unknown text stays readable", () => {
  assert.equal(currentLanguage(), "ko");
  assert.equal(t("탱크 {0}", 2), "탱크 2");
  setLanguage("en");
  assert.equal(t("탱크 {0}", 2), "Tank 2");
  assert.equal(t("없는 문구 {0}", undefined), "없는 문구 ");
  setLanguage("ko");
});

test("engine messages keep their values, wrapping and unknown text", () => {
  const range = "ValueError: 구속 fin-1 → tube-2: 없는 부품입니다.";
  assert.equal(translateMessage(range), range);
  setLanguage("en");
  assert.equal(
    translateMessage(range),
    "ValueError: Joint fin-1 → tube-2: the part does not exist.",
  );
  assert.equal(
    translateMessage(
      "핀 세트 1의 STEP 단면을 복합 베벨(hexagonal) 형상으로 인식했습니다. 질량은 측정한 단면 두께 분포로 계산합니다.",
    ),
    "Fin set 1: recognized the STEP section as compound bevel (hexagonal). Mass uses the measured thickness distribution.",
  );
  assert.equal(
    translateMessage("CSV 열을 확인하세요. mach, cd"),
    "Check the CSV columns. mach, cd",
  );
  assert.equal(translateMessage("알 수 없는 메시지"), "알 수 없는 메시지");
  setLanguage("ko");
});
