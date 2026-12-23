import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { CoachSelectorCard } from '../components/CoachSelectorCard';
import { ConfirmationCard } from '../components/ConfirmationCard';
import { ResultTable } from '../components/ResultTable';
import { ScoreBreakdownCard } from '../components/ScoreBreakdownCard';
import { StatusBadge } from '../components/StatusBadge';
import { ToolActivity } from '../components/ToolActivity';

describe('Structured UI Components', () => {
  it('renders StatusBadge with accessible text label alongside icon', () => {
    render(<StatusBadge status="ASSIGNED" />);
    expect(screen.getByText('ASSIGNED')).toBeInTheDocument();
  });

  it('renders all 5 weighted rows in ScoreBreakdownCard with tabular scores', () => {
    render(
      <ScoreBreakdownCard
        cohortCode="QEA26SD001"
        trainerName="Amit Verma"
        breakdown={{
          skill_score: 40,
          availability_score: 20,
          workload_score: 15,
          experience_score: 15,
          previous_cohorts_score: 3,
          total_score: 93,
          explanation: 'Matched',
        }}
      />,
    );
    expect(screen.getByText('93 / 100')).toBeInTheDocument();
    expect(screen.getByText('Skill Match')).toBeInTheDocument();
    expect(screen.getByText('Availability')).toBeInTheDocument();
    expect(screen.getByText('Workload')).toBeInTheDocument();
    expect(screen.getByText('Experience')).toBeInTheDocument();
    expect(screen.getByText('Track Record')).toBeInTheDocument();
  });

  it('renders ConfirmationCard with equal Confirm/Cancel actions and locks when decided', async () => {
    const onDecide = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(
      <ConfirmationCard
        hitl={{
          hitl_id: 'hitl-1',
          thread_id: 't1',
          action_name: 'Cancel Cohort',
          tool_name: 'change_cohort_status',
          target_ids: ['cohort:1'],
          consequence_summary: 'Trainer workload will drop from 3 to 2.',
          status: 'PENDING',
          expires_at: new Date(Date.now() + 300_000).toISOString(),
          destructive: true,
        }}
        onDecide={onDecide}
      />,
    );

    const confirmBtn = screen.getByRole('button', { name: 'Confirm' });
    const cancelBtn = screen.getByRole('button', { name: 'Cancel' });
    expect(confirmBtn).toBeInTheDocument();
    expect(cancelBtn).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(confirmBtn);
    });
    expect(onDecide).toHaveBeenCalledWith('hitl-1', 't1', 'APPROVE', {
      proceed_valid_only: false,
      confirmed_mismatch: false,
      apply_to_linked_record: false,
    });

    rerender(
      <ConfirmationCard
        hitl={{
          hitl_id: 'hitl-1',
          thread_id: 't1',
          action_name: 'Cancel Cohort',
          tool_name: 'change_cohort_status',
          target_ids: ['cohort:1'],
          consequence_summary: 'Trainer workload will drop from 3 to 2.',
          status: 'EXECUTED',
          expires_at: new Date(Date.now() + 300_000).toISOString(),
          destructive: true,
        }}
        onDecide={onDecide}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Confirm' })).not.toBeInTheDocument();
    expect(screen.getByText(/Recorded decision:/)).toBeInTheDocument();
  });

  it('renders CoachSelectorCard with no default selection, live search, and unassigned option', () => {
    const onSelect = vi.fn();
    render(
      <CoachSelectorCard
        coaches={[
          { user_id: 10, name: 'Priya Sharma', email: 'priya@cognizant.com', cohort_count: 3 },
          { user_id: 11, name: 'Amit Verma', email: 'amit@cognizant.com', cohort_count: 1 },
        ]}
        onSelect={onSelect}
      />,
    );

    const submitBtn = screen.getByRole('button', { name: 'Use selected owner' });
    expect(submitBtn).toBeDisabled();

    // Filter down to Priya
    fireEvent.change(screen.getByLabelText('Search coach by name or email'), {
      target: { value: 'priya' },
    });
    expect(screen.getByText('Priya Sharma')).toBeInTheDocument();
    expect(screen.queryByText('Amit Verma')).not.toBeInTheDocument();

    fireEvent.click(screen.getByText('Priya Sharma'));
    expect(submitBtn).toBeEnabled();
    fireEvent.click(submitBtn);
    expect(onSelect).toHaveBeenCalledWith(
      'Assign Coach Priya Sharma (user_id: 10) as the cohort owner.',
    );
  });

  it('renders ToolActivity with plain step names instead of generic operation count', () => {
    render(
      <ToolActivity
        events={[
          { tool: 'select_records', ok: true, summary: 'Found 6 trainers', status: 'done' },
          {
            tool: 'delete_trainer',
            ok: true,
            summary: 'Waiting for your confirmation',
            status: 'done',
          },
        ]}
      />,
    );
    expect(
      screen.getByText(/Found 6 trainers · Waiting for your confirmation/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Completed 2 operations/)).not.toBeInTheDocument();
  });

  it('renders ResultTable with full-word headers, em dash, StatusBadge, zero raw field names, and empty state', () => {
    const { rerender } = render(
      <MemoryRouter>
        <ResultTable
          entity="trainer"
          totalCount={12500}
          initialRows={[
            {
              trainer_id: 1,
              name: 'Rahul Kumar',
              email: 'rahul@cognizant.com',
              skill_set: 'Java, SQL',
              current_workload: 1,
              max_workload: 5,
              available_from: '2026-08-01',
              available_till: '2026-12-31',
            },
          ]}
          filterSummary="active trainers"
          definitionUsed="active_trainers: deleted_at IS NULL"
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(/10,000\+ trainers/)).toBeInTheDocument();
    expect(screen.getAllByText('Rahul Kumar').length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText('active_trainers')).not.toBeInTheDocument();

    rerender(
      <MemoryRouter>
        <ResultTable
          entity="cohort"
          totalCount={1}
          initialRows={[
            {
              cohort_id: 7,
              cohort_code: 'Cohort1',
              stream: 'Software Development',
              status: 'UNASSIGNED',
              coach_name: 'Amit Sharma',
              assigned_trainer_name: null,
              start_date: '2023-10-01',
              trainee_count: 20,
            },
          ]}
          filterSummary="active cohorts"
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole('button', { name: 'Cohort' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Coach' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Trainer' })).toBeInTheDocument();
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(1);

    rerender(
      <MemoryRouter>
        <ResultTable
          entity="cohort"
          totalCount={0}
          initialRows={[]}
          filterSummary="cohorts matching Denver, UNASSIGNED"
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(/No cohorts match/)).toBeInTheDocument();
  });

  it('renders ConfirmationCard FAILED state with Retry, reason_code, and linked-user checkbox', async () => {
    const onDecide = vi.fn().mockResolvedValue(undefined);
    render(
      <ConfirmationCard
        hitl={{
          hitl_id: 'hitl-fail',
          thread_id: 't1',
          action_name: 'Soft Delete Trainer',
          tool_name: 'delete_trainer',
          target_ids: ['trainer:6'],
          consequence_summary: 'Soft-delete trainer Aman.',
          status: 'FAILED',
          reason_code: 'FOREIGN_KEY_VIOLATION',
          failed_step: 'delete_trainer',
          error_message: 'Referenced by active cohort',
          linked_user: { user_id: 10, name: 'Aman', email: 'aman@example.com', role: 'TRAINER' },
          expires_at: new Date(Date.now() + 300_000).toISOString(),
          destructive: true,
        }}
        onDecide={onDecide}
      />,
    );
    expect(screen.getByText(/FOREIGN_KEY_VIOLATION/)).toBeInTheDocument();
    const linkedCheckbox = screen.getByRole('checkbox');
    expect(linkedCheckbox).not.toBeChecked();
    fireEvent.click(linkedCheckbox);
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    });
    expect(onDecide).toHaveBeenCalledWith('hitl-fail', 't1', 'APPROVE', {
      proceed_valid_only: false,
      confirmed_mismatch: false,
      apply_to_linked_record: true,
    });
  });

  it('renders ConfirmationCard 2-click mismatch guard and valid-rows-only gate', () => {
    const onDecide = vi.fn().mockResolvedValue(undefined);
    render(
      <ConfirmationCard
        hitl={{
          hitl_id: 'hitl-mismatch',
          thread_id: 't1',
          action_name: 'Soft Delete Trainer',
          tool_name: 'delete_trainer',
          target_ids: ['trainer:6'],
          consequence_summary: 'Soft-delete trainer Aman.',
          status: 'PENDING',
          requested_name: 'Ayush',
          matched_name: 'Aman',
          requires_second_click: true,
          valid_count: 1,
          invalid_count: 1,
          invalid_rows: [{ row_number: 2, reason: 'Invalid end date' }],
          expires_at: new Date(Date.now() + 300_000).toISOString(),
          destructive: true,
        }}
        onDecide={onDecide}
      />,
    );
    const confirmBtn = screen.getByRole('button', { name: 'Confirm' });
    expect(confirmBtn).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm this record' }));
    expect(confirmBtn).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox'));
    expect(confirmBtn).toBeEnabled();
  });
});
