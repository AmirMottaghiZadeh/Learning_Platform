const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const { test } = require('node:test');

const context = { exports: {} };
vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/utils/lessonText.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText, context);
const { parseLessonText, latinMeasureNumbers } = context.exports;

const lines = text => JSON.parse(JSON.stringify(parseLessonText(text))).flatMap(b => b.lines);

test('whatever stands before a colon after a sentence break is a bold label, at any length', () => {
  const [short] = lines('- شایع: تهوع و سردرد');
  assert.deepEqual(short, { label: 'شایع', text: 'تهوع و سردرد' });
  const long = 'در بیماران با نارسایی متوسط تا شدید کلیوی که تحت همودیالیز منظم نیستند و کراتینین بالای ۲ دارند';
  const [item] = lines(`- ${long}: دوز کاهش یابد`);
  assert.deepEqual(item, { label: long, text: 'دوز کاهش یابد' });
});

test('a dose line before a colon is a label too: no word-count or digit rule remains', () => {
  const [item] = lines('- Take 2 tablets: with food');
  assert.deepEqual(item, { label: 'Take 2 tablets', text: 'with food' });
});

test('a colon inside an unclosed parenthesis is content, not a label', () => {
  const line = '- درمان (شامل: استراحت و مایعات) ادامه یابد';
  assert.deepEqual(lines(line), [{ label: null, text: line.slice(2) }]);
});

test('a run-together bullet splits before every sentence that ends on a colon', () => {
  const block = parseLessonText('- دوز ۲۰۰ میلی‌گرم دو بار در روز. نارسایی کبدی: منع مصرف دارد');
  assert.equal(block[0].lines.length, 2);
  assert.equal(block[0].lines[1].label, 'نارسایی کبدی');
  assert.equal(block[0].lines[1].text, 'منع مصرف دارد');
});

test('Persian digits in front of a unit become Latin digits', () => {
  assert.equal(latinMeasureNumbers('دوز ۲۲.۵ mg/kg است'), 'دوز 22.5 mg/kg است');
  assert.equal(latinMeasureNumbers('هر ۳۰ دقیقه یک بار'), 'هر 30 دقیقه یک بار');
  assert.equal(latinMeasureNumbers('۱۰٪ محلول'), '10٪ محلول');
  assert.equal(latinMeasureNumbers('۱ تا ۲ هفته'), '1 تا 2 هفته');
  assert.equal(latinMeasureNumbers('۲-۴ روز'), '2-4 روز');
});

test('digits that do not stand before a unit keep their Persian form', () => {
  assert.equal(latinMeasureNumbers('۳ بیمار در کارآزمایی'), '۳ بیمار در کارآزمایی');
  assert.equal(latinMeasureNumbers('فصل ۲ از راهنمای بالینی'), 'فصل ۲ از راهنمای بالینی');
});

test('the monograph keeps the label bold after digit conversion', () => {
  const [item] = lines('- بزرگسالان: ۲۲.۵ mg/kg هر ۱۲ ساعت');
  assert.equal(item.label, 'بزرگسالان');
  assert.equal(item.text, '22.5 mg/kg هر 12 ساعت');
});

test('the supplement monographs write their bullets with "•", and they parse as bullets', () => {
  const block = JSON.parse(JSON.stringify(parseLessonText(
    '• بزرگسالان: ۵۰۰ میکروگرم در روز\n• بارداری: ۷۷۰ میکروگرم در روز',
  )));
  assert.equal(block.length, 2);
  assert.equal(block[0].kind, 'bullet');
  assert.deepEqual(block[0].lines, [{ label: 'بزرگسالان', text: '500 میکروگرم در روز' }]);
  assert.deepEqual(block[1].lines, [{ label: 'بارداری', text: '770 میکروگرم در روز' }]);
});

test('a grouped number converts whole, separator and all', () => {
  assert.equal(latinMeasureNumbers('۱٬۳۰۰ میکروگرم'), '1,300 میکروگرم');
  assert.equal(latinMeasureNumbers('۳٬۰۰۰ میکروگرم RAE'), '3,000 میکروگرم RAE');
  assert.equal(latinMeasureNumbers('۱٬۲۰۰ تا ۱٬۵۰۰ میلی‌گرم'), '1,200 تا 1,500 میلی‌گرم');
  // The separator never splits a number into half-Persian, half-Latin.
  assert.ok(!/[۰-۹]/.test(latinMeasureNumbers('۳٬۰۰۰ میکروگرم')));
});

test('a grouped number with no unit keeps its Persian form', () => {
  assert.equal(latinMeasureNumbers('۱٬۳۰۰ نفر'), '۱٬۳۰۰ نفر');
});
