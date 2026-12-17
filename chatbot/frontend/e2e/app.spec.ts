import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

const MOCK_COACH_USER = {
  user_id: 1,
  email: 'coach01@cognizant.com',
  name: 'Amit Sharma',
  role: 'COACH',
  available_roles: ['COACH'],
  coach_id: 1,
  trainer_id: null,
};

async function installApiRoutes(page: import('@playwright/test').Page) {
  await page.route('**/api/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;

    if (path === '/api/auth/refresh') {
      return route.fulfill({
        status: 401,
        contentType: 'application/json',
        body: JSON.stringify({ message: 'No session' }),
      });
    }
    if (path === '/api/auth/login') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'e2e-access-token',
          token_type: 'Bearer',
          expires_in: 900,
          csrf_token: 'e2e-csrf',
          user: MOCK_COACH_USER,
        }),
      });
    }
    if (path === '/api/notifications/unread-count') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ unread_count: 2 }),
      });
    }
    if (path === '/api/agent/threads') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ threads: [] }),
      });
    }
    if (path === '/api/cohorts') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ count: 0, cohorts: [] }),
      });
    }
    if (path === '/api/trainers') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ count: 0, trainers: [] }),
      });
    }
    if (path.startsWith('/api/notifications?')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ notifications: [] }),
      });
    }
    if (path.startsWith('/api/agent/history')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ thread_id: 't1', messages: [] }),
      });
    }
    if (path === '/api/agent/chat') {
      const body = req.postDataJSON() as { message?: string; thread_id?: string };
      const msg = body?.message ?? '';
      const threadId = body?.thread_id ?? 't1';

      if (msg.toLowerCase().includes('cancel')) {
        const hitl = {
          hitl_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
          thread_id: threadId,
          action_name: 'Cancel Cohort',
          tool_name: 'change_cohort_status',
          target_ids: ['cohort:1'],
          consequence_summary: 'Cancel cohort QEA26SD001. Trainer workload drops from 1 to 0.',
          status: 'PENDING',
          expires_at: new Date(Date.now() + 600_000).toISOString(),
          destructive: true,
        };
        const sse = [
          `event: tool_started\ndata: ${JSON.stringify({ tool: 'change_cohort_status' })}\n\n`,
          `event: confirmation_required\ndata: ${JSON.stringify(hitl)}\n\n`,
          `event: token\ndata: ${JSON.stringify({ delta: 'Confirmation required before cancelling **QEA26SD001**.' })}\n\n`,
          `event: done\ndata: ${JSON.stringify({
            thread_id: threadId,
            content: 'Confirmation required before cancelling **QEA26SD001**.',
            tool_events: [{ tool: 'change_cohort_status', ok: false, error: 'Confirmation required' }],
            cards: [],
            pending_hitl: hitl,
          })}\n\n`,
        ].join('');
        return route.fulfill({ status: 200, contentType: 'text/event-stream', body: sse });
      }

      const cohort = {
        cohort_id: 1,
        cohort_code: 'QEA26SD001',
        service_line: 'QEA',
        stream: 'Software Development',
        required_skill: 'Java, Spring Boot',
        trainee_count: 50,
        start_date: '2026-09-01',
        end_date: '2026-11-30',
        location: 'Chennai',
        coach_user_id: 1,
        assigned_trainer_id: 1,
        assigned_trainer_name: 'Rahul Kumar',
        status: 'ASSIGNED',
        allocation_score: 85.0,
        version: 0,
      };
      const sse = [
        `event: tool_started\ndata: ${JSON.stringify({ tool: 'search_cohorts' })}\n\n`,
        `event: tool_finished\ndata: ${JSON.stringify({ tool: 'search_cohorts', ok: true, summary: '1 result(s)' })}\n\n`,
        `event: token\ndata: ${JSON.stringify({ delta: 'Found **1 assigned cohort**: `QEA26SD001`.' })}\n\n`,
        `event: done\ndata: ${JSON.stringify({
          thread_id: threadId,
          content: 'Found **1 assigned cohort**: `QEA26SD001`.',
          tool_events: [{ tool: 'search_cohorts', ok: true, summary: '1 result(s)' }],
          cards: [{ type: 'cohort_list', cohorts: [cohort] }],
          pending_hitl: null,
        })}\n\n`,
      ].join('');
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body: sse });
    }
    if (path === '/api/agent/confirm') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          hitl_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
          status: 'EXECUTED',
          idempotent_replay: false,
          result: { ok: true },
        }),
      });
    }
    if (path === '/api/coach/emails') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          emails: [
            {
              email_id: 10,
              sender_email: 'aryan@gmail.com',
              subject: 'New Cohort QEA26SD099',
              body: 'Java Spring Boot cohort in Chennai',
              received_at: '2026-12-17T10:00:00Z',
              outcome: null,
            },
          ],
        }),
      });
    }
    if (path === '/api/agent/email-sync') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          processed_count: 1,
          outcomes: [
            {
              email_id: 10,
              subject: 'New Cohort QEA26SD099',
              cohort_id: 99,
              cohort_code: 'QEA26SD099',
              outcome: 'CREATED',
              status: 'ASSIGNED',
              assigned_trainer_name: 'Amit Verma',
              allocation_score: 93,
            },
          ],
        }),
      });
    }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({}) });
  });
}

test('Two-section login, welcome screen, chat turn, sidebar collapse, HITL, email sync, and WCAG AA', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installApiRoutes(page);
  await page.goto('/');

  // WCAG 2.2 AA check on Login Screen
  const axeLogin = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(axeLogin.violations).toEqual([]);

  // 1. Sign in
  await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('coach123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Hello! Welcome to TrainMate.' })).toBeVisible();

  // WCAG 2.2 AA check on Welcome & Chat Workspace
  const axeChat = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(axeChat.violations).toEqual([]);

  // 2. Sidebar collapse & every collapsed icon navigation + profile popover
  const sidebar = page.getByLabel('Sidebar navigation');
  await sidebar.getByRole('button', { name: 'Collapse sidebar' }).click();
  await expect(sidebar.getByRole('button', { name: 'Expand sidebar' })).toBeVisible();
  await sidebar.getByRole('link', { name: 'Cohorts' }).click();
  await expect(page).toHaveURL(/\/cohorts$/);
  await sidebar.getByRole('link', { name: 'Trainers' }).click();
  await expect(page).toHaveURL(/\/trainers$/);
  await sidebar.getByRole('link', { name: 'Notifications' }).click();
  await expect(page).toHaveURL(/\/notifications$/);
  await sidebar.getByRole('link', { name: 'Chat' }).click();
  await expect(page).toHaveURL(/\/$/);
  await sidebar.getByRole('button', { name: 'Account and profile' }).click();
  await expect(page.getByRole('menu', { name: 'Account details' })).toBeVisible();
  await page.keyboard.press('Escape');
  await sidebar.getByRole('button', { name: 'Expand sidebar' }).click();
  await expect(sidebar.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible();

  // Insights collapse & expand
  await page.getByRole('button', { name: 'Toggle insights panel' }).click();
  await expect(page.getByText('Quick Insights')).toBeHidden();
  await page.getByRole('button', { name: 'Toggle insights panel' }).click();
  await expect(page.getByText('Quick Insights')).toBeVisible();

  // 3. Suggestion click -> chat turn + structured cohort table
  await page.getByRole('button', { name: 'Show active cohorts' }).click();
  await expect(page.getByText('Completed 1 operation')).toBeVisible();
  await expect(page.getByText('Rahul Kumar').first()).toBeVisible();

  // 4. HITL confirmation flow
  await page.getByLabel('Message', { exact: true }).fill('Cancel cohort 1');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('Cancel cohort QEA26SD001. Trainer workload drops from 1 to 0.').first()).toBeVisible();
  await page.getByRole('button', { name: 'Confirm' }).first().click();
  await expect(page.getByText(/Recorded decision:.*EXECUTED/).first()).toBeVisible();

  // 5. Coach email sync flow
  await sidebar.getByRole('link', { name: 'Coach Inbox' }).click();
  await expect(page.getByRole('heading', { name: 'Coach Intake Inbox' })).toBeVisible();
  await page.getByRole('button', { name: 'Sync Admin emails' }).click();
  await expect(page.getByText('Last Sync Run (1 processed)')).toBeVisible();
  await expect(page.getByText('CREATED').first()).toBeVisible();
});

const RESPONSIVE_VIEWPORTS = [
  { name: '320px', width: 320, height: 568 },
  { name: '360px', width: 360, height: 640 },
  { name: '375px', width: 375, height: 667 },
  { name: '375px-landscape', width: 667, height: 375 },
  { name: '390px', width: 390, height: 844 },
  { name: '430px', width: 430, height: 932 },
  { name: '640px', width: 640, height: 900 },
  { name: '768px', width: 768, height: 1024 },
  { name: '1024px', width: 1024, height: 768 },
  { name: '1280px', width: 1280, height: 800 },
  { name: '1366px', width: 1366, height: 768 },
  { name: '1440px', width: 1440, height: 900 },
  { name: '1920px', width: 1920, height: 1080 },
];

for (const vp of RESPONSIVE_VIEWPORTS) {
  test(`No horizontal overflow at ${vp.name}`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await installApiRoutes(page);
    await page.goto('/');

    const signInOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(signInOverflow).toBe(false);

    await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
    await page.getByLabel('Password', { exact: true }).fill('coach123');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: 'Hello! Welcome to TrainMate.' })).toBeVisible();

    const workspaceOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(workspaceOverflow).toBe(false);
  });
}

test('No horizontal overflow at 200% browser zoom on 1280px desktop', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installApiRoutes(page);
  await page.goto('/');
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '32px';
  });

  await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('coach123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Hello! Welcome to TrainMate.' })).toBeVisible();

  const zoomOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(zoomOverflow).toBe(false);
});
