/**
 * The upstream summaries are already structured plain text -- lines starting
 * "- " are a bullet list (true for 10 of the 12 clinical fields, e.g. dose,
 * contraindications, adverse reactions), and a line often opens with a
 * "label: " before its content (e.g. "مکانیسم اثر: ...", "شایع: ...",
 * "نادر: ..."). This recovers both instead of inventing structure the source
 * doesn't have.
 *
 * One bullet often carries several such "issue: ..." items run together
 * ("... ۲۰۰ میلی‌گرم دو بار در روز. نارسایی متوسط تا شدید کبدی: منع مصرف
 * دارد."). Each issue after the first starts its own line -- inside the same
 * bullet, so it reads as one item rather than a new paragraph.
 *
 * The two fields that are *not* bulleted (mechanism, and most of pregnancy)
 * are each one dense, unbroken paragraph; each sentence becomes its own line
 * there, again within the one block.
 */
export type LessonLine = { label: string | null; text: string };
export type LessonBlock = { kind: "bullet" | "paragraph"; lines: LessonLine[] };

// A label is the sentence that ends on a colon ("نارسایی خفیف کبدی (کلاس A
// چایلد-پیو): ...", "شایع: ..."). It runs from one word to a whole clause,
// so there is no length or word-count limit: whatever stands before the
// colon -- and starts after a sentence break -- is the label, and it is
// drawn bold. A colon that sits inside an unclosed parenthesis is content,
// not a label.
const LABEL_SPLIT = /^([^:：]+)[:：]\s+(.+)$/s;

function parenDepth(text: string): number {
  let depth = 0;
  for (const ch of text) {
    if (ch === "(") depth++;
    else if (ch === ")" && depth > 0) depth--;
  }
  return depth;
}

function splitLabel(line: string): LessonLine {
  const m = line.match(LABEL_SPLIT);
  if (!m) return { label: null, text: line };
  const label = m[1].trim();
  const isLabel = label.length > 0 && parenDepth(label) === 0;
  return isLabel ? { label, text: m[2].trim() } : { label: null, text: line };
}

// The whitespace after a sentence end that's followed by a new "issue:"
// label -- the point where a run-together bullet gets a line break. Any
// sentence before a colon counts, however long it is.
const ISSUE_BREAK = /(?<=[.!?؟])\s+(?=[^.!?؟:：\n]+[:：]\s)/;

// A number written with Persian digits in front of a unit reads as a Latin
// run once the unit is isolated ("۲۲.۵ mg/kg", "۳۰ دقیقه"): the digits
// become Latin too, so the number and its unit are one piece of text. A
// range ("۲ تا ۴ روز") converts on both sides, or the two numbers would
// come out in different scripts.
const LATIN_UNIT = "(?:mg|mcg|µg|μg|g|kg|mL|ml|L|IU|mmol|mEq|ng|pg|mm|cm|m|h|hr|min|sec|bpm|Hz|kcal|cal|mg\\/kg|mL\\/kg|%|٪|°C|°F)";
const FA_UNIT = "(?:میلی‌گرم|میکروگرم|گرم|کیلوگرم|میلی‌لیتر|لیتر|درصد|درجه|واحد|میلی‌واحد|دقیقه|ساعت|روز|هفته|ماه|سال|بار|نوبت|قطره|قرص|کپسول|اسپری|آمپول|ویال)";
const FA_DIGITS = "۰-۹٠-٩";
// The thousands separators ("٬", "،", ",") belong to the number: without
// them the match starts after the separator, so only the last group of
// "۱٬۳۰۰" turned Latin and the rest stayed Persian on screen.
const FA_NUM = `([${FA_DIGITS}]+(?:[٬،,][${FA_DIGITS}]+)*(?:[.٫][${FA_DIGITS}]+)?)`;
const FA_NUMBER_UNIT = new RegExp(
  `${FA_NUM}(?:\\s*(?:تا|الی|to|[-–—])\\s*${FA_NUM})?(\\s*)(?=${LATIN_UNIT}|${FA_UNIT})`,
  "g",
);
const LATIN_DIGIT: Record<string, string> = {
  "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
  "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
};

/** Persian digits in front of a unit become Latin digits. */
export function latinMeasureNumbers(text: string): string {
  return text.replace(FA_NUMBER_UNIT, (all, _first: string, _second: string | undefined, space: string) => {
    const body = space ? all.slice(0, -space.length) : all;
    return body
      .replace(/[۰-۹٠-٩]/g, (d) => LATIN_DIGIT[d])
      .replace(/[٬،]/g, ",")
      .replace(/٫/g, ".")
      + space;
  });
}

// A period inside parentheses is an abbreviation ("(e.g. ...)", "(... St.
// John's wort)"), not the end of a sentence: a piece that leaves a "(" open
// is joined with the next one, so the line break -- and a label's bold --
// never cuts through a parenthesis.
function joinOpenParens(pieces: string[]): string[] {
  const out: string[] = [];
  for (const piece of pieces) {
    const prev = out[out.length - 1];
    if (prev !== undefined && parenDepth(prev) > 0) out[out.length - 1] = `${prev} ${piece}`;
    else out.push(piece);
  }
  return out;
}

// Splits after a sentence-ending mark only when it's followed by whitespace
// (and then more text) -- a decimal like "0.4" never has a space right
// after its period, so it's never mistaken for a sentence break.
function splitSentences(text: string): string[] {
  return joinOpenParens(
    text
      .split(/(?<=[.!?؟])\s+(?=\S)/)
      .map((s) => s.trim())
      .filter(Boolean),
  );
}

function splitIssues(text: string): string[] {
  return joinOpenParens(
    text
      .split(ISSUE_BREAK)
      .map((s) => s.trim())
      .filter(Boolean),
  );
}

export function parseLessonText(source: string): LessonBlock[] {
  const blocks: LessonBlock[] = [];
  let paraLines: string[] = [];
  const text = latinMeasureNumbers(source);
  const flushParagraph = () => {
    if (paraLines.length === 0) return;
    const body = paraLines.join(" ");
    const sentences = splitSentences(body);
    blocks.push({ kind: "paragraph", lines: (sentences.length > 0 ? sentences : [body]).map(splitLabel) });
    paraLines = [];
  };
  // The source occasionally splits one bullet across two at a period inside
  // parentheses ("- ... St" / "- John's Wort): ..."): a bullet left with an
  // open "(" takes the next one in.
  let openBullet: { block: LessonBlock; raw: string } | null = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const bullet = line.match(/^(?:-|•)\s+(.*)$/);
    if (bullet) {
      flushParagraph();
      if (openBullet && parenDepth(openBullet.raw) > 0) {
        openBullet.raw = `${openBullet.raw} ${bullet[1]}`;
        openBullet.block.lines = splitIssues(openBullet.raw).map(splitLabel);
        continue;
      }
      const block: LessonBlock = { kind: "bullet", lines: splitIssues(bullet[1]).map(splitLabel) };
      blocks.push(block);
      openBullet = { block, raw: bullet[1] };
    } else {
      openBullet = null;
      paraLines.push(line);
    }
  }
  flushParagraph();
  return blocks;
}
