import fs from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const WIDTHS = [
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
  return {
    message_id: seq,
    role: isUser ? 'user' : 'assistant',
    content: isUser
      ? `Check cohort status batch ${seq}`
      : `Batch ${seq}: ${seq % 4 === 0 ? '2 trainers available.' : '1 cohort unassigned.'}`,
    tool_events: seq === 10 ? [{ tool: 'search_cohorts', ok: true, summary: '1 found', status: 'done' }] : [],
    cards: [],
    created_at: created,
  };
});

async function installQualityRoutes(page: Page) {
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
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
        body: JSON.stringify({
          access_token: 'tok',
          csrf_token: 'csrf',
          expires_in: 900,
          user: {
            user_id: 6,
            name: 'Aryan Verma',
            email: 'admin01@cognizant.com',
            role: 'ADMIN',
            available_roles: ['ADMIN', 'COACH'],
          },
        }),
      });
    }
    if (p === '/api/notifications/unread-count') {
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ unread_count: 1 }) });
    }
    if (p === '/api/agent/threads') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          threads: [{ thread_id: 't-long', title: 'Java Chennai cohort review', updated_at: new Date().toISOString() }],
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
    if (p === '/api/insights/summary') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          role: 'ADMIN',
          total_cohorts: 4,
          active_cohorts: 3,
          pending_allocations: 1,
          active_trainers: 5,
          total_trainers: 6,
          unread_notifications: 1,
          pending_emails: 0,
          total_emails: 0,
        }),
      });
    }
    if (p === '/api/notifications') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ notifications: [], next_cursor: null, has_more: false }),
      });
    }
    if (p === '/api/admin/users') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          users: [
            { user_id: 1, name: 'Amit Sharma', email: 'coach01@cognizant.com', role: 'COACH', available_roles: ['COACH'] },
          ],
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  });
}

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Email or Login ID').fill('admin01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('admin123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'How can I help?' })).toBeVisible();
}

test('Static style audit: zero backdrop-filter, gradients, or glass tokens in src', () => {
  const srcRoot = path.resolve(process.cwd(), 'src');
  const offenders: string[] = [];

  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (/\.(css|ts|tsx)$/.test(entry.name)) {
        const content = fs.readFileSync(full, 'utf8');
        if (/backdrop-filter|backdropFilter|linear-gradient|radial-gradient|--glass-|--ambient-|--brand-glow/.test(content)) {
          offenders.push(path.relative(srcRoot, full));
        }
      }
    }
  };
  walk(srcRoot);
  expect(offenders).toEqual([]);
});

test('Repetition, style, and accessibility audit on Sign-In and 12-message Chat', async ({ page }) => {
  await installQualityRoutes(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();

  // Sign-In checks
  const signInAudit = await page.evaluate(() => {
    const isVisible = (el: Element) => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    return {
      logos: Array.from(document.querySelectorAll('[data-brand-logo]')).filter(isVisible).length,
      backdrops: Array.from(document.querySelectorAll('*')).filter(
        (el) => isVisible(el) && window.getComputedStyle(el).backdropFilter !== 'none',
      ).length,
      gradients: Array.from(document.querySelectorAll('*')).filter(
        (el) => isVisible(el) && window.getComputedStyle(el).backgroundImage.includes('gradient'),
      ).length,
    };
  });
  expect(signInAudit).toEqual({ logos: 1, backdrops: 0, gradients: 0 });

  const axeLogin = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(axeLogin.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);

  // Sign in & open 12-message thread
  await signIn(page);
  await page.getByRole('button', { name: 'Java Chennai cohort review' }).click();
  await expect(page.getByText('Batch 12: 2 trainers available.')).toBeVisible();

  const chatAudit = await page.evaluate(() => {
    const isVisible = (el: Element) => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const logos = Array.from(document.querySelectorAll('[data-brand-logo]')).filter(isVisible).length;
    const assistantNames = Array.from(document.querySelectorAll('span')).filter(
      (el) => isVisible(el) && el.textContent?.trim() === 'TrainMate Assistant',
    ).length;
    const copyTextButtons = Array.from(document.querySelectorAll('button')).filter(
      (el) => isVisible(el) && el.textContent?.trim() === 'Copy',
    ).length;
    const backdrops = Array.from(document.querySelectorAll('*')).filter(
      (el) => isVisible(el) && window.getComputedStyle(el).backdropFilter !== 'none',
    ).length;
    const gradients = Array.from(document.querySelectorAll('*')).filter(
      (el) => isVisible(el) && window.getComputedStyle(el).backgroundImage.includes('gradient'),
    ).length;
    const emojiRe = /[\u{1F300}-\u{1FAFF}]/u;
    const hasEmoji = emojiRe.test(document.body.innerText);
    return { logos, assistantNames, copyTextButtons, backdrops, gradients, hasEmoji };
  });
  expect(chatAudit).toEqual({
    logos: 1,
    assistantNames: 0,
    copyTextButtons: 0,
    backdrops: 0,
    gradients: 0,
    hasEmoji: false,
  });

  const axeChat = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(axeChat.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')).toEqual([]);
});

test('Responsive layout matrix: zero overflow, 44px touch targets, 16px phone inputs', async ({ page }) => {
  await installQualityRoutes(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await signIn(page);
  await page.getByRole('button', { name: 'Java Chennai cohort review' }).click();
  await expect(page.getByText('Batch 12: 2 trainers available.')).toBeVisible();

  for (const vp of WIDTHS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const metrics = await page.evaluate(() => {
      const vw = window.innerWidth;
      const overflowX = document.documentElement.scrollWidth > vw + 1;
      const isVisible = (el: Element) => {
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || Number(st.opacity) === 0) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      };
      const logos = Array.from(document.querySelectorAll('[data-brand-logo]')).filter(isVisible).length;
      const smallInputs: number[] = [];
      if (vw < 640) {
        for (const el of document.querySelectorAll('input, textarea, select')) {
          if (!isVisible(el)) continue;
          const fs = parseFloat(window.getComputedStyle(el).fontSize);
          if (fs < 16) smallInputs.push(fs);
        }
      }
      const ta = document.querySelector('textarea');
      const taRect = ta?.getBoundingClientRect();
      const sendBtn = document.querySelector('button[aria-label="Send message"]');
      const sendRect = sendBtn?.getBoundingClientRect();
      return {
        overflowX,
        logos,
        smallInputs,
        sendW: sendRect ? Math.round(sendRect.width) : 0,
        sendH: sendRect ? Math.round(sendRect.height) : 0,
        composerInView: taRect ? taRect.bottom <= window.innerHeight + 1 : false,
      };
    });

    expect(metrics.overflowX, `horizontal overflow at ${vp.name}`).toBe(false);
    expect(metrics.logos, `logo count at ${vp.name}`).toBe(1);
    expect(metrics.smallInputs, `inputs < 16px at ${vp.name}`).toEqual([]);
    expect(metrics.sendW, `send width at ${vp.name}`).toBeGreaterThanOrEqual(44);
    expect(metrics.sendH, `send height at ${vp.name}`).toBeGreaterThanOrEqual(44);
    expect(metrics.composerInView, `composer inside viewport at ${vp.name}`).toBe(true);
  }
});

test('Mobile keyboard simulation keeps header, composer, and last message visible', async ({ page }) => {
  const cases = [
    { start: { width: 390, height: 844 }, open: { width: 390, height: 470 }, name: '390x844->470' },
    { start: { width: 360, height: 640 }, open: { width: 360, height: 350 }, name: '360x640->350' },
    { start: { width: 844, height: 390 }, open: { width: 844, height: 220 }, name: 'landscape 844x390->220' },
  ];

  await installQualityRoutes(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await page.getByRole('button', { name: 'Open navigation menu' }).click();
  await page.getByRole('button', { name: 'Java Chennai cohort review' }).click();
  await expect(page.getByText('Batch 12: 2 trainers available.')).toBeVisible();

  for (const c of cases) {
    await page.setViewportSize(c.start);
    await page.waitForTimeout(100);
    await page.focus('#chat-input');
    await page.setViewportSize(c.open);
    await page.waitForTimeout(150);

    const kb = await page.evaluate(() => {
      const ta = document.querySelector('#chat-input');
      const header = Array.from(document.querySelectorAll('.mobile-topbar, .chat-panel-header')).find(
        (el) => el.getBoundingClientRect().height > 0,
      );
      const rows = document.querySelectorAll('[data-testid="chat-message-row"]');
      const last = rows[rows.length - 1];
      return {
        vh: window.innerHeight,
        docScrollTop: document.documentElement.scrollTop,
        composerBottom: ta ? Math.round(ta.getBoundingClientRect().bottom) : 9999,
        headerTop: header ? Math.round(header.getBoundingClientRect().top) : -1,
        headerBottom: header ? Math.round(header.getBoundingClientRect().bottom) : -1,
        lastMsgBottom: last ? Math.round(last.getBoundingClientRect().bottom) : 9999,
        lastMsgTop: last ? Math.round(last.getBoundingClientRect().top) : 9999,
      };
    });

    expect(kb.docScrollTop, `${c.name} docScrollTop`).toBe(0);
    expect(kb.headerTop, `${c.name} headerTop`).toBeGreaterThanOrEqual(0);
    expect(kb.headerBottom, `${c.name} headerBottom`).toBeLessThanOrEqual(kb.vh);
    expect(kb.composerBottom, `${c.name} composerBottom`).toBeLessThanOrEqual(kb.vh + 1);
    expect(kb.lastMsgBottom, `${c.name} lastMsgBottom`).toBeLessThanOrEqual(kb.composerBottom + 20);
  }
});
