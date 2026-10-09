// Same fictional fixtures as the formal-QML runner; no production behavior is changed.
const { chromium } = require('C:/Users/86178/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

async function main() {
  const root = path.resolve(__dirname, '..');
  const output = path.join(root, '.artifacts/object-workspace/visual/html-reference');
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const report = { syntheticOnly: true, shellNormalization: 'Outer browser/sample frame, sample toolbar and duplicate sidebar brand removed; caption height normalized to formal 40px.', cases: [], errors: [] };
  try {
    for (const width of [960, 1320, 1920]) for (const theme of ['light', 'dark']) {
      const height = width === 960 ? 680 : width === 1320 ? 880 : 1080;
      const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
      page.on('pageerror', error => report.errors.push(String(error)));
      page.on('request', request => {
        if (/^https?:/.test(request.url())) report.errors.push(`External request: ${request.url()}`);
      });
      await page.addInitScript(({ theme }) => {
        const names = ['林晓', '周宁', '陈月', '赵辰', '许安', '苏禾'];
        localStorage.setItem('fuge-ui-redesign-v1-workflow', JSON.stringify({ theme, collapsed: false, glass: false, greeting: '你好 {称呼}，虚构验收样例。', suffix: '妈妈' }));
        let model;
        Object.defineProperty(window, 'FugePrototypeModel', {
          get: () => model,
          set(value) {
            model = value;
            model.makeFriends = () => Array.from({ length: 200 }, (_, i) => ({
              id: `friend-${i + 1}`, source: i + 2, name: names[i % 6], account: `wxid_mock_${String(i + 1).padStart(3, '0')}`,
              suffix: '使用全局', greeting: '虚构验收 {称呼}', valid: true, error: '', selected: i < 6, status: '待选择'
            }));
            model.makeContacts = () => Array.from({ length: 72 }, (_, i) => ({
              id: i + 1, nickname: names[i % 6], remark: `虚构联系人 ${String(i + 1).padStart(3, '0')}`,
              phone: `FICTION-${String(i + 1).padStart(3, '0')}`, wechatId: `wxid_fiction_contact_${String(i + 1).padStart(3, '0')}`,
              account: `fictional_${String(i + 1).padStart(3, '0')}`, description: '仅布局验收，不会读取或发送', type: 'friend'
            }));
          }
        });
      }, { theme });
      await page.goto(pathToFileURL(path.join(root, 'prototypes/fuge-ui-redesign/workflow.html')).href);
      await page.addStyleTag({ content: 'body{padding:0}.app{border:0;border-radius:0;box-shadow:none}.titlebar{height:40px;min-height:40px}.prototype-tools,.sidebar-signature,.demo-label{display:none!important}' });
      await page.locator('#recipients').evaluate(field => {
        field.value = '林晓\n周宁\n陈月\n赵辰\n许安\n苏禾';
        field.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await page.locator('#message-template').fill('你好 {name}，\n这是虚构布局验收消息。\n附件仅为合成样例，不会发送。');
      await page.locator('#message-template').blur();
      while (await page.locator('[data-remove-attachment]').count())
        await page.locator('[data-remove-attachment]').first().click();
      const fixture = path.join(root, '.artifacts/object-workspace/visual/native-review/offscreen/1320x880-light-side216-qt1/fixtures');
      await page.locator('#attachment-picker').setInputFiles([
        path.join(fixture, 'fictional-layout.png'), path.join(fixture, 'fictional-notes.txt')
      ]);
      const scenario = { width, height, theme, scenes: [] };
      for (const [workspace, scene] of [['message', 'message'], ['friends', 'friend'], ['contacts', 'contact']]) {
        await page.locator(`.workspace-navigation [data-workspace="${workspace}"]`).click();
        await page.waitForTimeout(100);
        const locator = page.locator(workspace === 'message' ? '#message-workspace' : workspace === 'friends' ? '#friends-workspace' : '#contacts-workspace');
        const filename = `${scene}-${width}-${theme}.png`;
        await locator.screenshot({ path: path.join(output, filename) });
        const geometry = await locator.evaluate(section => {
          const bounds = section.getBoundingClientRect();
          const selectors = ['.page-header', '.object-recipients', '.object-content-editor',
            '.message-input', '.workflow-friend-tools', '.friend-grid', '.compose-summary',
            '.object-account-pane', '.object-contact-tools', '.contact-grid', '.workspace-footer'];
          const result = {};
          for (const selector of selectors) {
            const element = section.querySelector(selector);
            if (!element || !element.getClientRects().length) continue;
            const rect = element.getBoundingClientRect();
            result[selector] = { x: rect.x - bounds.x, y: rect.y - bounds.y,
              width: rect.width, height: rect.height };
          }
          const row = section.querySelector('.data-table tbody tr');
          if (row) result.rowHeight = row.getBoundingClientRect().height;
          const input = section.querySelector('.text-edit');
          if (input) result.editorFontSize = getComputedStyle(input).fontSize;
          return result;
        });
        scenario.scenes.push({ scene, filename, bounds: await locator.boundingBox(), geometry });
      }
      report.cases.push(scenario);
      await page.close();
    }
  } finally {
    fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify(report, null, 2));
    await browser.close();
  }
  if (report.errors.length) throw new Error(JSON.stringify(report.errors));
  console.log(`${report.cases.length} local Edge reference cases captured.`);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
