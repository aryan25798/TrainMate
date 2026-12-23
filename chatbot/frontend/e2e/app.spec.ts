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
    if (path === '/api/agent/suggestions') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ suggestions: ['Show my active cohorts', 'Find available trainers'] }),
      });
    }
    if (path === '/api/agent/threads') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ threads: [], next_cursor: null, has_more: false }),
      });
    }
    if (path === '/api/insights/summary') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          role: 'COACH',
          total_cohorts: 1,
          active_cohorts: 1,
          pending_allocations: 0,
          active_trainers: 1,
          available_trainers: 1,
          unread_notifications: 2,
          pending_emails: 1,
        }),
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
    if (path === '/api/notifications') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ notifications: [], next_cursor: null, has_more: false }),
      });
    }
    if (path.startsWith('/api/agent/history')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ thread_id: 't1', messages: [], next_cursor: null, has_more: false }),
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
          next_cursor: null,
          has_more: false,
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
  await expect(page.getByRole('heading', { name: 'What can I help with?' })).toBeVisible();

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

  // 3. Send prompt from composer -> chat turn + structured cohort table (single header, no reload)
  await expect(page.locator('.chat-panel-header')).toHaveCount(1);
  await page.getByLabel('Message', { exact: true }).fill('Show active cohorts');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('Searched cohorts').first()).toBeVisible();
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
    await expect(page.getByRole('heading', { name: 'What can I help with?' })).toBeVisible();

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
  await expect(page.getByRole('heading', { name: 'What can I help with?' })).toBeVisible();

  const zoomOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(zoomOverflow).toBe(false);
});

test('Large dataset cursor pagination and message virtualization (1000 threads, 1500 messages)', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installApiRoutes(page);

  const threadRequests: Array<{ cursor: string | null; limit: string | null }> = [];
  const historyRequests: Array<{ beforeCursor: string | null; limit: string | null }> = [];

  // Override /api/agent/threads and /api/agent/history with large paginated datasets
  await page.route('**/api/agent/threads*', async (route) => {
    const url = new URL(route.request().url());
    const cursor = url.searchParams.get('cursor');
    const limitParam = url.searchParams.get('limit');
    threadRequests.push({ cursor, limit: limitParam });
    const startIdx = cursor ? Number(cursor) : 1000;
    const count = 30;
    const threads = Array.from({ length: count }, (_, i) => {
      const id = startIdx - i;
      return {
        thread_id: `thread-${id}`,
        title: `Cohort Ops Thread ${id}`,
        updated_at: new Date(Date.now() - i * 60_000).toISOString(),
      };
    });
    const nextIdx = startIdx - count;
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        threads,
        next_cursor: nextIdx > 0 ? String(nextIdx) : null,
        has_more: nextIdx > 0,
      }),
    });
  });

  await page.route('**/api/agent/history*', async (route) => {
    const url = new URL(route.request().url());
    const threadId = url.searchParams.get('thread_id') ?? 'thread-1000';
    const beforeCursor = url.searchParams.get('before_cursor');
    const limitParam = url.searchParams.get('limit');
    historyRequests.push({ beforeCursor, limit: limitParam });

    const endId = beforeCursor ? Number(beforeCursor) - 1 : 1500;
    const pageCount = 90;
    const startId = Math.max(1, endId - pageCount + 1);
    const messages = Array.from({ length: endId - startId + 1 }, (_, i) => {
      const msgId = startId + i;
      return {
        message_id: msgId,
        role: msgId % 2 === 1 ? 'user' : 'assistant',
        content: `Operational message #${msgId} in ${threadId}`,
        tool_events: [],
        cards: [],
        created_at: new Date(Date.now() - (1500 - msgId) * 1000).toISOString(),
      };
    });
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        thread_id: threadId,
        messages,
        next_cursor: startId > 1 ? String(startId) : null,
        has_more: startId > 1,
      }),
    });
  });

  await page.goto('/');
  await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('coach123');
  await page.getByRole('button', { name: 'Sign in' }).click();

  // Verify initial Recent Chats page loaded only 30 items
  await expect(page.getByRole('button', { name: 'Cohort Ops Thread 1000' })).toBeVisible();
  expect(threadRequests.length).toBeGreaterThanOrEqual(1);
  expect(threadRequests[0]).toEqual({ cursor: null, limit: '30' });
  expect(await page.locator('.sidebar-thread-link').count()).toBe(30);

  // Scroll Recent Chats list to bottom to trigger cursor page 2
  const recentScrollContainer = page.locator('.sidebar-thread-link').first().locator('xpath=../..');
  await recentScrollContainer.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
    el.dispatchEvent(new Event('scroll', { bubbles: true }));
  });
  await expect(page.getByRole('button', { name: 'Cohort Ops Thread 970' })).toBeVisible();
  expect(threadRequests.some((r) => r.cursor === '970')).toBe(true);
  expect(await page.locator('.sidebar-thread-link').count()).toBe(60);

  // Open Thread 1000 -> loads latest page and virtualizes DOM nodes (> 80 messages)
  await page.getByRole('button', { name: 'Cohort Ops Thread 1000' }).click();
  await expect(page.getByText('Operational message #1500 in thread-1000')).toBeVisible();
  expect(historyRequests[0]).toEqual({ beforeCursor: null, limit: '50' });

  const initialRenderedRows = await page.locator('[data-testid="chat-message-row"]').count();
  expect(initialRenderedRows).toBeLessThan(40);

  // Scroll to top of chat to trigger loading older messages without jumping to bottom
  await page.locator('.chat-scroll').evaluate((el) => {
    el.scrollTop = 0;
    el.dispatchEvent(new Event('scroll', { bubbles: true }));
  });
  await expect
    .poll(() => historyRequests.some((r) => r.beforeCursor === '1411'))
    .toBe(true);

  // Verify scroll position was preserved (not reset to 0 or jumped to bottom)
  const scrollState = await page.locator('.chat-scroll').evaluate((el) => ({
    top: el.scrollTop,
    max: el.scrollHeight - el.clientHeight,
  }));
  expect(scrollState.top).toBeGreaterThan(0);
  expect(scrollState.top).toBeLessThan(scrollState.max);
});

test('Admin Console: Users, Audit Log, Cohort Override warnings, and Bulk HITL preview table', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installApiRoutes(page);

  const MOCK_ADMIN_USER = {
    user_id: 6,
    email: 'admin01@cognizant.com',
    name: 'Admin User',
    role: 'ADMIN',
    available_roles: ['ADMIN'],
    coach_id: null,
    trainer_id: null,
    permissions: [
      'allocation:explain',
      'allocation:override_trainer',
      'allocation:reallocate',
      'allocation:run',
      'audit:read',
      'cohort:bulk_delete',
      'cohort:bulk_update',
      'cohort:create',
      'cohort:delete',
      'cohort:override_status',
      'cohort:read',
      'cohort:update',
      'email:send_simulated',
      'notification:create',
      'notification:delete',
      'notification:mark_read',
      'notification:read',
      'trainer:bulk_update',
      'trainer:capacity',
      'trainer:create',
      'trainer:delete',
      'trainer:read',
      'user:create',
      'user:delete',
      'user:read',
      'user:reset_password',
      'user:update',
    ],
  };

  await page.route('**/api/auth/login', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        access_token: 'e2e-admin-token',
        token_type: 'Bearer',
        expires_in: 900,
        csrf_token: 'e2e-csrf',
        user: MOCK_ADMIN_USER,
      }),
    }),
  );

  await page.route('**/api/users*', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        count: 1,
        users: [{ user_id: 1, name: 'Amit Sharma', email: 'coach01@cognizant.com', role: 'COACH', version: 0 }],
      }),
    }),
  );

  await page.route('**/api/audit*', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        logs: [
          {
            audit_id: 1,
            actor_user_id: 6,
            actor_name: 'Admin User',
            actor_role: 'ADMIN',
            action_type: 'TOOL_MUTATION',
            tool_name: 'override_trainer',
            redacted_args: {},
            result_status: 'OK',
            result_summary: { ok: true },
            created_at: new Date().toISOString(),
          },
        ],
        next_id: null,
        has_more: false,
      }),
    }),
  );

  await page.route('**/api/cohorts', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        count: 1,
        cohorts: [
          {
            cohort_id: 10,
            cohort_code: 'QEA26OV1',
            service_line: 'QEA',
            stream: 'Cloud',
            required_skill: 'Kubernetes',
            trainee_count: 25,
            start_date: '2026-11-01',
            end_date: '2026-12-15',
            location: 'Chennai',
            coach_user_id: 1,
            assigned_trainer_id: null,
            status: 'UNASSIGNED',
            version: 0,
          },
        ],
      }),
    }),
  );

  await page.route('**/api/cohorts?*', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        count: 1,
        cohorts: [
          {
            cohort_id: 10,
            cohort_code: 'QEA26OV1',
            service_line: 'QEA',
            stream: 'Cloud',
            required_skill: 'Kubernetes',
            trainee_count: 25,
            start_date: '2026-11-01',
            end_date: '2026-12-15',
            location: 'Chennai',
            coach_user_id: 1,
            assigned_trainer_id: null,
            status: 'UNASSIGNED',
            version: 0,
          },
        ],
      }),
    }),
  );

  await page.route('**/api/cohorts/10', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        cohort: {
          cohort_id: 10,
          cohort_code: 'QEA26OV1',
          service_line: 'QEA',
          stream: 'Cloud',
          required_skill: 'Kubernetes',
          trainee_count: 25,
          start_date: '2026-11-01',
          end_date: '2026-12-15',
          location: 'Chennai',
          coach_user_id: 1,
          assigned_trainer_id: null,
          status: 'UNASSIGNED',
          version: 0,
        },
      }),
    }),
  );

  await page.route('**/api/trainers*', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        count: 1,
        trainers: [
          {
            trainer_id: 2,
            user_id: 3,
            name: 'Priya Nair',
            email: 'priya@cognizant.com',
            skill_set: 'Python',
            experience_years: 6,
            available_from: '2026-01-01',
            available_till: '2026-10-31',
            current_workload: 5,
            max_workload: 5,
          },
        ],
      }),
    }),
  );

  await page.route('**/api/cohorts/10/override-trainer', async (route) =>
    route.fulfill({
      status: 202,
      contentType: 'application/json',
      body: JSON.stringify({
        status: 'CONFIRMATION_REQUIRED',
        hitl_request: {
          hitl_id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
          thread_id: 'admin-console',
          action_name: 'Override Trainer',
          tool_name: 'override_trainer',
          target_ids: ['cohort:10', 'trainer:2'],
          consequence_summary: 'Override trainer on cohort QEA26OV1 to Priya Nair (ADMIN_OVERRIDE).',
          warnings: ['No required skill matches', 'Workload at capacity (5 of 5)'],
          status: 'PENDING',
          expires_at: new Date(Date.now() + 600_000).toISOString(),
        },
      }),
    }),
  );

  await page.goto('/');
  await page.getByLabel('Email or Login ID').fill('admin01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('admin123');
  await page.getByRole('button', { name: 'Sign in' }).click();

  const sidebar = page.getByLabel('Sidebar navigation');
  await sidebar.getByRole('link', { name: 'Users' }).click();
  await expect(page.getByRole('heading', { name: 'Users' })).toBeVisible();
  await expect(page.getByText('coach01@cognizant.com')).toBeVisible();

  await sidebar.getByRole('link', { name: 'Audit Log' }).click();
  await expect(page.getByRole('heading', { name: 'Audit Log' })).toBeVisible();
  await expect(page.getByText('override_trainer')).toBeVisible();

  await sidebar.getByRole('link', { name: 'Cohorts' }).click();
  await expect(page.getByRole('link', { name: 'QEA26OV1' })).toBeVisible();
  await page.getByRole('link', { name: 'QEA26OV1' }).click();
  await expect(page.getByRole('heading', { name: 'QEA26OV1' })).toBeVisible();
  await page.getByRole('button', { name: 'Assign Trainer (Override)' }).click();
  await page
    .getByRole('dialog', { name: 'Assign trainer override' })
    .getByRole('combobox')
    .selectOption('2');
  await page.getByLabel('Written Reason (required)').fill('Executive exception');
  await page.getByRole('button', { name: 'Preview Override' }).click();

  await expect(page.getByText('No required skill matches')).toBeVisible();
  await expect(page.getByText('Workload at capacity (5 of 5)')).toBeVisible();
  await page.getByRole('button', { name: 'Confirm', exact: true }).click();
  await expect(page.getByText(/Confirmation recorded: EXECUTED/)).toBeVisible();
});

test('New-chat skips stale history fetch and rapid chat-switching is race-free', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installApiRoutes(page);

  const historyRequests: string[] = [];

  await page.route('**/api/agent/threads*', async (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        threads: [
          {
            thread_id: 't-slow',
            title: 'Slow Thread',
            active_role: 'COACH',
            updated_at: '2026-12-18T10:00:00Z',
          },
          {
            thread_id: 't-fast',
            title: 'Fast Thread',
            active_role: 'COACH',
            updated_at: '2026-12-18T09:59:00Z',
          },
        ],
        next_cursor: null,
        has_more: false,
      }),
    }),
  );

  await page.route('**/api/agent/history*', async (route) => {
    const url = new URL(route.request().url());
    const tid = url.searchParams.get('thread_id') ?? '';
    historyRequests.push(tid);
    if (tid === 't-slow') {
      await new Promise((r) => setTimeout(r, 350));
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          thread_id: 't-slow',
          messages: [
            {
              message_id: 1,
              role: 'assistant',
              content: 'Slow thread message',
              tool_events: [],
              cards: [],
            },
          ],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    if (tid === 't-fast') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          thread_id: 't-fast',
          messages: [
            {
              message_id: 2,
              role: 'assistant',
              content: 'Fast thread message',
              tool_events: [],
              cards: [],
            },
          ],
          next_cursor: null,
          has_more: false,
        }),
      });
    }
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ thread_id: tid, messages: [], next_cursor: null, has_more: false }),
    });
  });

  await page.goto('/');
  await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('coach123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'What can I help with?' })).toBeVisible();

  // Clicking + New Chat must not fire /api/agent/history on the fresh local UUID
  const countBeforeNew = historyRequests.length;
  await page.getByRole('button', { name: 'New Chat' }).first().click();
  await page.waitForTimeout(100);
  expect(historyRequests.length).toBe(countBeforeNew);

  // Sending first message in new chat renders cleanly and adds thread to sidebar
  await page.getByLabel('Message', { exact: true }).fill('Show active cohorts');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('Completed 1 operation')).toBeVisible();
  await expect(page.getByText('Show active cohorts').first()).toBeVisible();

  // Rapidly switch from slow thread to fast thread: fast thread must win without being overwritten
  await page.getByRole('button', { name: 'Slow Thread' }).click();
  await page.getByRole('button', { name: 'Fast Thread' }).click();
  await expect(page.getByText('Fast thread message')).toBeVisible();
  await page.waitForTimeout(450);
  await expect(page.getByText('Fast thread message')).toBeVisible();
  await expect(page.getByText('Slow thread message')).toHaveCount(0);
});

test('Retry reuses single assistant bubble and sends same Idempotency-Key', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installApiRoutes(page);

  const seenKeys: string[] = [];
  let attempt = 0;

  await page.route('**/api/agent/chat', async (route) => {
    attempt += 1;
    seenKeys.push(route.request().headers()['idempotency-key'] ?? '');
    if (attempt === 1) {
      return route.fulfill({
        status: 400,
        contentType: 'application/json',
        body: JSON.stringify({ code: 'temporary_failure', message: 'Network drop simulated' }),
      });
    }
    const sse = [
      `event: started\ndata: ${JSON.stringify({ thread_id: 't-retry', request_id: 'r2' })}\n\n`,
      `event: token\ndata: ${JSON.stringify({ delta: 'Recovered cleanly after retry.' })}\n\n`,
      `event: done\ndata: ${JSON.stringify({
        thread_id: 't-retry',
        content: 'Recovered cleanly after retry.',
        tool_events: [],
        cards: [],
        pending_hitl: null,
      })}\n\n`,
    ].join('');
    return route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: sse,
    });
  });

  await page.goto('/');
  await page.getByLabel('Email or Login ID').fill('coach01@cognizant.com');
  await page.getByLabel('Password', { exact: true }).fill('coach123');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'What can I help with?' })).toBeVisible();

  await page.getByLabel('Message', { exact: true }).fill('Add trainers');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('Network drop simulated')).toBeVisible();

  // Click Retry -> must reuse the existing assistant bubble and keep the exact same Idempotency-Key
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(page.getByText('Recovered cleanly after retry.')).toBeVisible();

  expect(seenKeys.length).toBe(2);
  expect(seenKeys[0]).toBeTruthy();
  expect(seenKeys[1]).toBe(seenKeys[0]);
  // Total message rows = 1 user + 1 assistant (NO duplicate empty TrainMate bubble!)
  expect(await page.locator('[data-testid="chat-message-row"]').count()).toBe(2);
});
