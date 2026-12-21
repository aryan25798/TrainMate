import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CoachSelectorCard } from '../components/CoachSelectorCard';
import { ConfirmationCard } from '../components/ConfirmationCard';
import { ScoreBreakdownCard } from '../components/ScoreBreakdownCard';
import { StatusBadge } from '../components/StatusBadge';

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
    expect(onDecide).toHaveBeenCalledWith('hitl-1', 't1', 'APPROVE');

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
});
