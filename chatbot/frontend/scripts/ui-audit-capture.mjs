import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '..');
const docsDir = path.resolve(frontendDir, '..', 'docs', 'ui-audit');

const phaseArg = process.argv.find((a) => a.startsWith('--phase='));
const phase = phaseArg ? phaseArg.split('=')[1] : 'before';
const outDir = path.join(docsDir, phase);
fs.mkdirSync(outDir, { recursive: true });

const PORT = 4173;
const BASE_URL = `http://127.0.0.1:${PORT}`;

const VIEWPORTS = [
  { name: '320', width: 320, height: 640 },
  { name: '360', width: 360, height: 640 },
  { name: '390', width: 390, height: 844 },
  { name: '430', width: 430, height: 932 },
  { name: '768', width: 768, height: 1024 },
  { name: '1024', width: 1024, height: 768 },
  { name: '1440', width: 1440, height: 900 },
  { name: '1920', width: 1920, height: 1080 },
  { name: 'landscape', width: 844, height: 390 },
];

const LONG_MESSAGES = Array.from({ length: 12 }, (_, i) => {
  const seq = i + 1;
  const isUser = seq % 2 === 1;
  const dayOffset = seq <= 4 ? 1 : 0;
  const created = new Date(Date.now() - dayOffset * 86_400_000 - (12 - seq) * 180_000).toISOString();
  if (seq === 10) {
    return {
      message_id: seq,
      role: 'assistant',
      content: 'Found 2 cohorts matching Java in Chennai. Top allocation match is Rahul Kumar (92/100).',
      tool_events: [{ tool: 'search_cohorts', ok: true, summary: '2 cohorts found', status: 'done' }],
      cards: [
        {
          type: 'cohort_list',
          cohorts: [
            {
              cohort_id: 1,
              cohort_code: 'QEA26SD001',
              service_line: 'QEA',
              stream: 'SDET',
              required_skill: 'Java',
              location: 'Chennai',
              trainee_count: 28,
              start_date: '2026-12-20',
              end_date: '2027-02-20',
              status: 'ASSIGNED',
              assigned_trainer_id: 1,
              assigned_trainer_name: 'Rahul Kumar',
              allocation_score: 92,
              version: 1,
            },
            {
              cohort_id: 2,
              cohort_code: 'QEA26SD002',
              service_line: 'QEA',
              stream: 'SDET',
              required_skill: 'Java, Spring',
              location: 'Chennai',
              trainee_count: 24,
              start_date: '2027-01-05',
              end_date: '2027-03-05',
              status: 'UNASSIGNED',
              assigned_trainer_id: null,
              assigned_trainer_name: null,
              allocation_score: null,
              version: 1,
            },
          ],
        },
      ],
      created_at: created,
    };
  }
  if (seq === 12) {
    return {
      message_id: seq,
      role: 'assistant',
      content: 'Please review and confirm cancelling cohort QEA26SD001.',
      tool_events: [],
      cards: [],
      hitl_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
      hitl_action_name: 'Cancel cohort',
      hitl_target_ids: ['cohort:1'],
      hitl_consequence_summary: 'Cancel QEA26SD001. Rahul Kumar workload drops from 2 to 1.',
      hitl_status: 'PENDING',
      hitl_expires_at: new Date(Date.now() + 600_000).toISOString(),
      created_at: created,
    };
  }
  return {
    message_id: seq,
    role: isUser ? 'user' : 'assistant',
    content: isUser
      ? `Check cohort status and trainer capacity batch #${seq}`
      : `Batch #${seq} summary: ${seq % 4 === 0 ? '2 trainers available in Chennai' : '1 cohort awaiting allocation'}.`,
    tool_events: [],
    cards: [],
    created_at: created,
  };
});

async function installRoutes(page, role = 'ADMIN') {
  const userObj =
    role === 'ADMIN'
      ? {
          user_id: 6,
          name: 'Aryan Verma',
          email: 'admin01@cognizant.com',
          role: 'ADMIN',
          available_roles: ['ADMIN', 'COACH'],
        }
      : {
          user_id: 1,
          name: 'Amit Sharma',
          email: 'coach01@cognizant.com',
          role: 'COACH',
          available_roles: ['COACH'],
        };

  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const p = url.pathname;

    if (p === '/api/auth/refresh') {
      return route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ code: 'unauthorized', message: 'Not signed in' }),
      });
    }
    if (p === '/api/auth/login') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: 'tok', csrf_token: 'csrf', expires_in: 900, user: userObj }),
      });
    }
    if (p === '/api/notifications/unread-count') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ unread_count: 2 }),
      });
    }
    if (p === '/api/insights/summary') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          role,
          total_cohorts: 12,
          active_cohorts: 7,
          pending_allocations: 3,
          active_trainers: 8,
          total_trainers: 10,
          unread_notifications: 2,
          pending_emails: 2,
          total_emails: 5,
        }),
      });
    }
    if (p === '/api/agent/threads') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          threads: [
            { thread_id: 't-long', title: 'Java Chennai cohort review', updated_at: new Date().toISOString() },
            { thread_id: 't-2', title: 'Trainer workload capacity check', updated_at: new Date(Date.now() - 3600_000).toISOString() },
            { thread_id: 't-3', title: 'Pending intake email sync', updated_at: new Date(Date.now() - 7200_000).toISOString() },
          ],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    if (p === '/api/agent/history') {
      const tid = url.searchParams.get('thread_id') ?? '';
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          thread_id: tid,
          messages: tid === 't-long' ? LONG_MESSAGES : [],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    if (p === '/api/admin/users') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          users: [
            { user_id: 1, name: 'Amit Sharma', email: 'coach01@cognizant.com', role: 'COACH', available_roles: ['COACH'] },
            { user_id: 2, name: 'Priya Nair', email: 'priya.nair@cognizant.com', role: 'TRAINER', available_roles: ['TRAINER'] },
            { user_id: 6, name: 'Aryan Verma', email: 'admin01@cognizant.com', role: 'ADMIN', available_roles: ['ADMIN', 'COACH'] },
          ],
        }),
      });
    }
    if (p === '/api/cohorts') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          count: 2,
          cohorts: [
            {
              cohort_id: 1,
              cohort_code: 'QEA26SD001',
              service_line: 'QEA',
              stream: 'SDET',
              required_skill: 'Java',
              location: 'Chennai',
              trainee_count: 28,
              start_date: '2026-12-20',
              end_date: '2027-02-20',
              status: 'ASSIGNED',
              assigned_trainer_id: 1,
              assigned_trainer_name: 'Rahul Kumar',
              allocation_score: 92,
              version: 1,
            },
            {
              cohort_id: 2,
              cohort_code: 'QEA26SD002',
              service_line: 'QEA',
              stream: 'SDET',
              required_skill: 'Python, SQL',
              location: 'Pune',
              trainee_count: 22,
              start_date: '2027-01-05',
              end_date: '2027-03-05',
              status: 'UNASSIGNED',
              assigned_trainer_id: null,
              assigned_trainer_name: null,
              allocation_score: null,
              version: 1,
            },
          ],
        }),
      });
    }
    if (p === '/api/cohorts/1') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          cohort: {
            cohort_id: 1,
            cohort_code: 'QEA26SD001',
            service_line: 'QEA',
            stream: 'SDET',
            required_skill: 'Java',
            location: 'Chennai',
            trainee_count: 28,
            start_date: '2026-12-20',
            end_date: '2027-02-20',
            status: 'ASSIGNED',
            assigned_trainer_id: 1,
            assigned_trainer_name: 'Rahul Kumar',
            allocation_score: 92,
            version: 1,
          },
          assigned_breakdown: {
            skill_score: 40,
            availability_score: 20,
            workload_score: 12,
            experience_score: 12,
            track_record_score: 8,
            total_score: 92,
          },
        }),
      });
    }
    if (p === '/api/trainers') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          count: 2,
          trainers: [
            { trainer_id: 1, name: 'Rahul Kumar', skills: ['Java', 'Spring'], location: 'Chennai', available_from: '2026-12-01', available_till: '2027-06-30', current_workload: 2, max_workload: 4 },
            { trainer_id: 2, name: 'Priya Nair', skills: ['Python', 'SQL'], location: 'Pune', available_from: '2026-12-01', available_till: '2027-08-31', current_workload: 3, max_workload: 3 },
          ],
        }),
      });
    }
    if (p === '/api/emails/coach-inbox') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          emails: [
            {
              email_id: 10,
              sender_email: 'admin01@cognizant.com',
              subject: 'New Cohort QEA26SD099',
              body: 'Java Spring Boot cohort in Chennai, 25 trainees.',
              received_at: '2026-12-19T10:00:00Z',
              outcome: 'CREATED',
            },
            {
              email_id: 11,
              sender_email: 'admin01@cognizant.com',
              subject: 'Duplicate QEA26SD001',
              body: 'Re-sent request for QEA26SD001.',
              received_at: '2026-12-19T11:00:00Z',
              outcome: 'SKIPPED_DUPLICATE',
            },
          ],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    if (p === '/api/notifications') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          notifications: [
            { notification_id: 1, user_id: 6, message: 'Rahul Kumar assigned to QEA26SD001 (92/100)', is_read: false, created_date: '2026-12-19T09:30:00Z' },
            { notification_id: 2, user_id: 6, message: 'QEA26SD002 is unassigned in Pune', is_read: true, created_date: '2026-12-18T16:10:00Z' },
          ],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  });
}

async function collectMetrics(page) {
  return page.evaluate(() => {
    const isVisible = (el) => {
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };

    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const overflowX = document.documentElement.scrollWidth > vw + 1;

    // Logos
    const logoEls = Array.from(document.querySelectorAll('[data-brand-logo], svg')).filter((el) => {
      if (el.hasAttribute('data-brand-logo')) return isVisible(el);
      // Fallback detection for BEFORE phase before data-brand-logo exists
      return el.getAttribute('viewBox') === '0 0 40 40' && isVisible(el);
    });

    // Backdrop-filter / gradient / glow
    let backdropCount = 0;
    let gradientCount = 0;
    let smallTextCount = 0;
    let smallInputCount = 0;
    let smallTouchCount = 0;

    for (const el of document.querySelectorAll('*')) {
      if (!isVisible(el)) continue;
      const st = window.getComputedStyle(el);
      if (st.backdropFilter && st.backdropFilter !== 'none') backdropCount += 1;
      if (st.backgroundImage && st.backgroundImage.includes('gradient')) gradientCount += 1;
      const tag = el.tagName.toLowerCase();
      if ((tag === 'input' || tag === 'textarea' || tag === 'select') && vw < 640) {
        if (parseFloat(st.fontSize) < 16) smallInputCount += 1;
      }
      if ((tag === 'p' || tag === 'span' || tag === 'a' || tag === 'button' || tag === 'li' || tag === 'td') && el.childNodes.length === 1 && el.childNodes[0].nodeType === 3 && el.textContent.trim().length > 2) {
        if (parseFloat(st.fontSize) < 14) smallTextCount += 1;
      }
      if ((tag === 'button' || tag === 'a' || tag === 'input' || tag === 'select') && vw < 640) {
        const r = el.getBoundingClientRect();
        if (r.width < 43.5 || r.height < 43.5) smallTouchCount += 1;
      }
    }

    // Repetition counts
    const textCounts = {};
    for (const el of document.querySelectorAll('p, span, h1, h2, h3, button, a, div')) {
      if (!isVisible(el)) continue;
      if (el.children.length > 0) continue;
      const txt = (el.textContent || '').trim();
      if (!txt) continue;
      if (txt.split(/\s+/).length > 3 || txt === 'TrainMate Assistant' || txt === 'Copy' || txt === 'TrainMate') {
        textCounts[txt] = (textCounts[txt] || 0) + 1;
      }
    }
    const repeatedPhrases = Object.entries(textCounts)
      .filter(([, c]) => c > 2)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 12);

    const assistantNameCount = Array.from(document.querySelectorAll('span')).filter(
      (el) => isVisible(el) && el.textContent?.trim() === 'TrainMate Assistant',
    ).length;
    const copyButtonCount = Array.from(document.querySelectorAll('button')).filter(
      (el) => isVisible(el) && el.textContent?.trim() === 'Copy',
    ).length;

    return {
      vw,
      vh,
      scrollWidth: document.documentElement.scrollWidth,
      overflowX,
      logoCount: logoEls.length,
      assistantNameCount,
      copyButtonCount,
      backdropCount,
      gradientCount,
      smallTextCount,
      smallInputCount,
      smallTouchCount,
      repeatedPhrases,
    };
  });
}

async function run() {
  const server = spawn(
    process.platform === 'win32' ? 'npx.cmd' : 'npx',
    ['vite', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'],
    { cwd: frontendDir, stdio: 'ignore', shell: process.platform === 'win32' },
  );

  // Wait for server
  for (let i = 0; i < 40; i += 1) {
    try {
      const r = await fetch(BASE_URL);
      if (r.ok) break;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }

  const browser = await chromium.launch();
  const report = { phase, screens: {}, keyboard: {} };

  try {
    // 1. Sign-in screen
    for (const vp of VIEWPORTS) {
      const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await ctx.newPage();
      await installRoutes(page);
      await page.goto(BASE_URL);
      await page.waitForSelector('#login-identifier');
      const m = await collectMetrics(page);
      report.screens[`signin-${vp.name}`] = m;
      await page.screenshot({ path: path.join(outDir, `signin-${vp.name}.png`), fullPage: false });
      await ctx.close();
    }

    // 2. Authenticated screens across key viewports (and all 9 viewports for chat-long)
    const captureAuthed = async (label, routePath, vp, afterLoad) => {
      const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await ctx.newPage();
      await installRoutes(page, label.includes('inbox') ? 'COACH' : 'ADMIN');
      await page.goto(BASE_URL);
      await page.fill('#login-identifier', 'admin01@cognizant.com');
      await page.fill('#login-password', 'admin123');
      await page.click('button[type="submit"]');
      await page.waitForSelector('main, textarea, .page-scroll');
      if (routePath !== '/') {
        await page.evaluate((p) => {
          window.history.pushState({}, '', p);
          window.dispatchEvent(new PopStateEvent('popstate'));
        }, routePath);
      }
      if (afterLoad) await afterLoad(page, vp);
      await page.waitForTimeout(350);
      const m = await collectMetrics(page);
      report.screens[`${label}-${vp.name}`] = m;
      await page.screenshot({ path: path.join(outDir, `${label}-${vp.name}.png`), fullPage: false });
      await ctx.close();
    };

    for (const vp of VIEWPORTS) {
      await captureAuthed('chat-empty', '/', vp);
      await captureAuthed('chat-long', '/?thread=t-long', vp, async (p) => {
        await p.waitForSelector('[data-testid="chat-message-row"]');
      });
    }

    const coreVps = [
      { name: '390', width: 390, height: 844 },
      { name: '768', width: 768, height: 1024 },
      { name: '1440', width: 1440, height: 900 },
    ];
    for (const vp of coreVps) {
      await captureAuthed('users', '/users', vp);
      await captureAuthed('cohort-detail', '/cohorts/1', vp);
      await captureAuthed('inbox', '/inbox', vp);
      await captureAuthed('notifications', '/notifications', vp);
    }

    // Drawer / History on mobile
    await captureAuthed('history-drawer', '/?thread=t-long', { name: '390', width: 390, height: 844 }, async (p) => {
      const btn = p.locator('button[aria-label*="menu" i], button[aria-label*="navigation" i]').first();
      if (await btn.count()) await btn.click();
    });

    // Keyboard simulation: 390x844 -> focus textarea -> 390x470
    const kbCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const kbPage = await kbCtx.newPage();
    await installRoutes(kbPage);
    await kbPage.goto(BASE_URL);
    await kbPage.fill('#login-identifier', 'admin01@cognizant.com');
    await kbPage.fill('#login-password', 'admin123');
    await kbPage.click('button[type="submit"]');
    await kbPage.waitForSelector('textarea');
    await kbPage.evaluate(() => {
      window.history.pushState({}, '', '/?thread=t-long');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    await kbPage.waitForSelector('[data-testid="chat-message-row"]');
    await kbPage.focus('textarea');
    await kbPage.setViewportSize({ width: 390, height: 470 });
    await kbPage.waitForTimeout(250);
    const kbMetrics = await kbPage.evaluate(() => {
      const ta = document.querySelector('textarea');
      const header = document.querySelector('header, .chat-panel-header, .mobile-topbar');
      const rows = document.querySelectorAll('[data-testid="chat-message-row"]');
      const last = rows[rows.length - 1];
      return {
        vh: window.innerHeight,
        docScrollTop: document.documentElement.scrollTop,
        docScrollHeight: document.documentElement.scrollHeight,
        textareaBottom: ta ? Math.round(ta.getBoundingClientRect().bottom) : null,
        textareaFontSize: ta ? window.getComputedStyle(ta).fontSize : null,
        headerTop: header ? Math.round(header.getBoundingClientRect().top) : null,
        headerVisible: header ? header.getBoundingClientRect().bottom > 0 : false,
        lastMsgBottom: last ? Math.round(last.getBoundingClientRect().bottom) : null,
      };
    });
    report.keyboard = kbMetrics;
    await kbPage.screenshot({ path: path.join(outDir, 'chat-keyboard-390x470.png'), fullPage: false });
    await kbCtx.close();

    fs.writeFileSync(path.join(docsDir, `${phase}-metrics.json`), JSON.stringify(report, null, 2));
    console.log(JSON.stringify({ phase, keyboard: report.keyboard, sampleChatLong1440: report.screens['chat-long-1440'], sampleChatLong390: report.screens['chat-long-390'], sampleSignin1440: report.screens['signin-1440'] }, null, 2));
  } finally {
    await browser.close();
    server.kill();
  }
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
